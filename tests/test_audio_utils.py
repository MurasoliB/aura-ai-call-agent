import array
import math

from call_agent.audio_utils import (
    TELEPHONY_SAMPLE_RATE,
    UtteranceDetector,
    chunk_bytes,
    pcm16_rms,
    pcm16_to_ulaw,
    pcm16_to_wav,
    resample_pcm16,
    ulaw_to_pcm16,
    wav_to_pcm16,
    wav_to_ulaw,
)


def _sine_pcm16(freq_hz: float, duration_sec: float, amplitude: int = 8000, rate: int = 8000) -> bytes:
    count = int(duration_sec * rate)
    samples = array.array(
        "h",
        (int(amplitude * math.sin(2 * math.pi * freq_hz * i / rate)) for i in range(count)),
    )
    return samples.tobytes()


def test_ulaw_roundtrip_preserves_signal_shape() -> None:
    pcm = _sine_pcm16(440.0, 0.1, amplitude=6000)
    ulaw = pcm16_to_ulaw(pcm)
    assert len(ulaw) == len(pcm) // 2
    decoded = ulaw_to_pcm16(ulaw)
    assert len(decoded) == len(pcm)
    assert abs(pcm16_rms(decoded) - pcm16_rms(pcm)) < 400


def test_wav_conversion_and_resampling() -> None:
    pcm_16k = _sine_pcm16(500.0, 0.1, amplitude=5000, rate=16000)
    wav_16k = pcm16_to_wav(pcm_16k, sample_rate=16000)
    pcm_8k = wav_to_pcm16(wav_16k, target_rate=TELEPHONY_SAMPLE_RATE)
    assert len(pcm_8k) == len(pcm_16k) // 2
    ulaw_8k = wav_to_ulaw(wav_16k, target_rate=TELEPHONY_SAMPLE_RATE)
    assert len(ulaw_8k) == len(pcm_8k) // 2


def test_resample_identity() -> None:
    pcm = _sine_pcm16(300.0, 0.05)
    assert resample_pcm16(pcm, 8000, 8000) == pcm


def test_chunk_bytes() -> None:
    chunks = chunk_bytes(b"abcdefghij", 4)
    assert chunks == [b"abcd", b"efgh", b"ij"]


def test_utterance_detector_emits_after_silence() -> None:
    detector = UtteranceDetector(
        sample_rate=8000,
        silence_threshold_rms=450,
        silence_duration_sec=0.4,
        min_speech_duration_sec=0.2,
    )
    silence = bytes(1600)  # 0.1s at 8kHz PCM16
    voice = _sine_pcm16(400.0, 0.1, amplitude=5000)

    assert detector.push(silence) is None
    for _ in range(3):
        assert detector.push(voice) is None
    emitted = None
    for _ in range(5):
        emitted = detector.push(silence)
        if emitted is not None:
            break
    assert emitted is not None
    assert len(emitted) > len(voice) * 3
