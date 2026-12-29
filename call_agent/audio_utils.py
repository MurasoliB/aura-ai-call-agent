from __future__ import annotations

import array
import io
import math
import struct
import wave
from dataclasses import dataclass

TELEPHONY_SAMPLE_RATE = 8000
MU_LAW_BIAS = 0x84
MU_LAW_CLIP = 32635


def _build_ulaw_decode_table() -> list[int]:
    table: list[int] = []
    for byte in range(256):
        val = ~byte & 0xFF
        sign = val & 0x80
        exponent = (val >> 4) & 0x07
        mantissa = val & 0x0F
        sample = ((mantissa << 3) + MU_LAW_BIAS) << exponent
        sample -= MU_LAW_BIAS
        table.append(-sample if sign else sample)
    return table


_ULAW_DECODE_TABLE = _build_ulaw_decode_table()


def _linear_to_ulaw_sample(sample: int) -> int:
    sign = 0
    if sample < 0:
        sign = 0x80
        sample = -sample
    if sample > MU_LAW_CLIP:
        sample = MU_LAW_CLIP
    sample += MU_LAW_BIAS

    exponent = 7
    mask = 0x4000
    while exponent > 0 and (sample & mask) == 0:
        exponent -= 1
        mask >>= 1

    mantissa = (sample >> (exponent + 3)) & 0x0F
    return (~(sign | (exponent << 4) | mantissa)) & 0xFF


def ulaw_to_pcm16(ulaw_bytes: bytes) -> bytes:
    """Decode ITU-T G.711 mu-law bytes into signed 16-bit little-endian PCM."""
    samples = array.array("h", (_ULAW_DECODE_TABLE[b] for b in ulaw_bytes))
    return samples.tobytes()


def pcm16_to_ulaw(pcm_bytes: bytes) -> bytes:
    """Encode signed 16-bit little-endian PCM bytes into ITU-T G.711 mu-law."""
    usable = len(pcm_bytes) - (len(pcm_bytes) % 2)
    samples = array.array("h")
    samples.frombytes(pcm_bytes[:usable])
    return bytes(_linear_to_ulaw_sample(s) for s in samples)


def pcm16_rms(pcm_bytes: bytes) -> float:
    """Compute root-mean-square amplitude for signed 16-bit little-endian PCM."""
    usable = len(pcm_bytes) - (len(pcm_bytes) % 2)
    if usable == 0:
        return 0.0
    samples = array.array("h")
    samples.frombytes(pcm_bytes[:usable])
    acc = sum(s * s for s in samples)
    return math.sqrt(acc / len(samples))


def pcm16_to_wav(pcm_bytes: bytes, sample_rate: int = TELEPHONY_SAMPLE_RATE) -> bytes:
    """Wrap raw mono PCM16 bytes in a WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def _stereo_to_mono_pcm16(pcm_bytes: bytes, channels: int) -> bytes:
    if channels <= 1:
        return pcm_bytes
    usable = len(pcm_bytes) - (len(pcm_bytes) % (2 * channels))
    samples = array.array("h")
    samples.frombytes(pcm_bytes[:usable])
    mono = array.array("h")
    for idx in range(0, len(samples), channels):
        frame_sum = sum(samples[idx : idx + channels])
        mono.append(int(frame_sum / channels))
    return mono.tobytes()


def resample_pcm16(pcm_bytes: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Linearly resample mono signed 16-bit PCM bytes between sample rates."""
    if src_rate == dst_rate or not pcm_bytes:
        return pcm_bytes
    usable = len(pcm_bytes) - (len(pcm_bytes) % 2)
    src = array.array("h")
    src.frombytes(pcm_bytes[:usable])
    if len(src) < 2:
        return pcm_bytes

    ratio = src_rate / dst_rate
    out_len = max(1, int(len(src) / ratio))
    dst = array.array("h")
    last_idx = len(src) - 1
    for i in range(out_len):
        pos = i * ratio
        left = int(pos)
        if left >= last_idx:
            dst.append(src[last_idx])
        else:
            frac = pos - left
            val = src[left] + (src[left + 1] - src[left]) * frac
            dst.append(max(-32768, min(32767, int(round(val)))))
    return dst.tobytes()


def wav_to_pcm16(wav_bytes: bytes, target_rate: int = TELEPHONY_SAMPLE_RATE) -> bytes:
    """Extract mono PCM16 bytes from a WAV buffer, resampling to target_rate if needed."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())

    if sampwidth == 1:
        pcm = array.array("h", ((b - 128) << 8 for b in raw)).tobytes()
    elif sampwidth == 2:
        pcm = raw
    elif sampwidth == 4:
        samples = array.array("h")
        for i in range(0, len(raw) - (len(raw) % 4), 4):
            val = struct.unpack_from("<i", raw, i)[0] >> 16
            samples.append(val)
        pcm = samples.tobytes()
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes")

    mono = _stereo_to_mono_pcm16(pcm, channels)
    return resample_pcm16(mono, framerate, target_rate)


def wav_to_ulaw(wav_bytes: bytes, target_rate: int = TELEPHONY_SAMPLE_RATE) -> bytes:
    """Convert WAV audio into 8kHz G.711 mu-law bytes."""
    return pcm16_to_ulaw(wav_to_pcm16(wav_bytes, target_rate=target_rate))


def chunk_bytes(data: bytes, chunk_size: int) -> list[bytes]:
    """Split raw audio bytes into fixed-size frames for streaming playback."""
    if chunk_size <= 0:
        return [data]
    return [data[i : i + chunk_size] for i in range(0, len(data), chunk_size)]


@dataclass
class UtteranceDetector:
    """Simple energy-based voice activity detector for telephony PCM16 audio."""

    sample_rate: int = TELEPHONY_SAMPLE_RATE
    silence_threshold_rms: int = 450
    silence_duration_sec: float = 1.1
    min_speech_duration_sec: float = 0.35
    max_utterance_sec: float = 20.0

    def __post_init__(self) -> None:
        self._buffer = bytearray()
        self._in_speech = False
        self._speech_samples = 0
        self._silence_samples = 0

    def reset(self) -> None:
        self._buffer.clear()
        self._in_speech = False
        self._speech_samples = 0
        self._silence_samples = 0

    def push(self, pcm16_chunk: bytes) -> bytes | None:
        """Feed a PCM16 chunk. Returns completed utterance PCM16 bytes or None."""
        usable = len(pcm16_chunk) - (len(pcm16_chunk) % 2)
        if usable == 0:
            return None
        chunk = pcm16_chunk[:usable]
        num_samples = usable // 2
        rms = pcm16_rms(chunk)
        is_voiced = rms >= self.silence_threshold_rms

        if not self._in_speech:
            if is_voiced:
                self._in_speech = True
                self._buffer.extend(chunk)
                self._speech_samples = num_samples
                self._silence_samples = 0
            return None

        self._buffer.extend(chunk)
        if is_voiced:
            self._speech_samples += num_samples
            self._silence_samples = 0
        else:
            self._silence_samples += num_samples

        speech_sec = self._speech_samples / self.sample_rate
        silence_sec = self._silence_samples / self.sample_rate
        total_sec = (len(self._buffer) // 2) / self.sample_rate

        if total_sec >= self.max_utterance_sec or silence_sec >= self.silence_duration_sec:
            if speech_sec >= self.min_speech_duration_sec:
                utterance = bytes(self._buffer)
                self.reset()
                return utterance
            self.reset()
        return None
