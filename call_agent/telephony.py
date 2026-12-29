from __future__ import annotations

import base64
import json
import logging
import uuid
from xml.sax.saxutils import escape

from fastapi import WebSocket, WebSocketDisconnect

from .assistant import PersonalCallAssistant
from .audio_utils import (
    TELEPHONY_SAMPLE_RATE,
    UtteranceDetector,
    chunk_bytes,
    pcm16_to_wav,
    ulaw_to_pcm16,
    wav_to_pcm16,
    wav_to_ulaw,
)
from .config import Settings
from .notifier import CallNotifier
from .sarvam_client import SarvamClient, SarvamError
from .store import CallStore

logger = logging.getLogger(__name__)


def build_twilio_stream_twiml(ws_url: str, caller_number: str = "") -> str:
    """Return TwiML that connects an incoming Twilio call to our bidirectional WebSocket."""
    escaped_url = escape(ws_url)
    escaped_caller = escape(caller_number)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        "<Connect>"
        f'<Stream url="{escaped_url}">'
        f'<Parameter name="caller" value="{escaped_caller}" />'
        "</Stream>"
        "</Connect>"
        "</Response>"
    )


class CallStreamSession:
    """Handles a live bidirectional telephony WebSocket for Twilio or Exotel."""

    def __init__(
        self,
        *,
        websocket: WebSocket,
        provider: str,
        settings: Settings,
        sarvam: SarvamClient,
        assistant: PersonalCallAssistant,
        store: CallStore,
        notifier: CallNotifier,
    ) -> None:
        self.ws = websocket
        self.provider = provider  # "twilio" or "exotel"
        self.settings = settings
        self.sarvam = sarvam
        self.assistant = assistant
        self.store = store
        self.notifier = notifier

        self.stream_sid: str = ""
        self.call_id: str = f"{provider}-{uuid.uuid4().hex[:12]}"
        self.caller_number: str = "Unknown"
        self.language_code: str = settings.default_language
        self.transcript: list[dict[str, str]] = []
        self.turn_count: int = 0
        self._finalized: bool = False
        self._speaking: bool = False
        self._created: bool = False

        self.detector = UtteranceDetector(
            sample_rate=TELEPHONY_SAMPLE_RATE,
            silence_threshold_rms=settings.silence_threshold_rms,
            silence_duration_sec=settings.silence_duration_sec,
            min_speech_duration_sec=settings.min_speech_duration_sec,
            max_utterance_sec=settings.max_utterance_sec,
        )

    def _ensure_call_record(self) -> None:
        if not self._created:
            self.store.create_call(
                call_id=self.call_id,
                provider=self.provider,
                caller_number=self.caller_number,
                language_code=self.language_code,
            )
            self._created = True

    async def _send_audio_bytes(self, audio_bytes: bytes) -> None:
        if not audio_bytes:
            return
        # 20ms chunks at 8kHz: 160 bytes for mu-law, 320 bytes for PCM16
        chunk_size = 160 if self.provider == "twilio" else 320
        for frame in chunk_bytes(audio_bytes, chunk_size):
            payload_b64 = base64.b64encode(frame).decode("ascii")
            message: dict[str, object] = {
                "event": "media",
                "media": {"payload": payload_b64},
            }
            if self.stream_sid:
                message["streamSid"] = self.stream_sid
            await self.ws.send_text(json.dumps(message))

    async def _speak(self, text: str) -> None:
        self._ensure_call_record()
        self.transcript.append({"role": "assistant", "text": text})
        self.store.append_turn(self.call_id, "assistant", text, self.language_code)

        if not self.sarvam.configured:
            logger.warning("SARVAM_API_KEY missing; skipping TTS audio send for: %s", text)
            return

        self._speaking = True
        try:
            wav_bytes = await self.sarvam.synthesize_wav(
                text=text,
                language_code=self.language_code,
                sample_rate=TELEPHONY_SAMPLE_RATE,
            )
            encoded = (
                wav_to_ulaw(wav_bytes, target_rate=TELEPHONY_SAMPLE_RATE)
                if self.provider == "twilio"
                else wav_to_pcm16(wav_bytes, target_rate=TELEPHONY_SAMPLE_RATE)
            )
            await self._send_audio_bytes(encoded)
        except SarvamError as exc:
            logger.error("Sarvam TTS error during call %s: %s", self.call_id, exc)
        finally:
            self._speaking = False
            self.detector.reset()

    async def _handle_utterance(self, pcm16_audio: bytes) -> bool:
        """Process one caller utterance. Returns True if the call should close."""
        if not self.sarvam.configured:
            return False

        wav_bytes = pcm16_to_wav(pcm16_audio, sample_rate=TELEPHONY_SAMPLE_RATE)
        try:
            stt = await self.sarvam.transcribe_wav(wav_bytes)
        except SarvamError as exc:
            logger.error("Sarvam STT error during call %s: %s", self.call_id, exc)
            return False

        caller_text = stt.transcript.strip()
        if not caller_text:
            return False

        if stt.language_code:
            self.language_code = stt.language_code

        self.turn_count += 1
        self._ensure_call_record()
        self.transcript.append({"role": "caller", "text": caller_text})
        self.store.append_turn(self.call_id, "caller", caller_text, self.language_code)

        reply = await self.assistant.respond(
            self.transcript[:-1],
            caller_text,
            self.turn_count,
            caller_number=self.caller_number,
        )
        await self._speak(reply)
        return self.assistant.should_end_call(caller_text, self.turn_count)

    async def _finalize(self) -> None:
        if self._finalized:
            return
        self._finalized = True
        self._ensure_call_record()
        summary = await self.assistant.summarize(self.caller_number, self.transcript)
        channels = await self.notifier.notify_call_summary(
            call_id=self.call_id,
            provider=self.provider,
            caller_number=self.caller_number,
            summary=summary,
            transcript=self.transcript,
        )
        self.store.finalize_call(self.call_id, summary.to_dict(), channels)

    async def run(self) -> None:
        await self.ws.accept()
        try:
            while True:
                raw_message = await self.ws.receive_text()
                event = json.loads(raw_message)
                event_type = event.get("event")

                if event_type == "start":
                    start_info = event.get("start") or {}
                    self.stream_sid = str(start_info.get("streamSid") or event.get("streamSid") or "")
                    self.call_id = str(
                        start_info.get("callSid") or start_info.get("call_sid") or self.call_id
                    )
                    custom_params = start_info.get("customParameters") or {}
                    self.caller_number = str(
                        custom_params.get("caller")
                        or start_info.get("from")
                        or start_info.get("caller")
                        or self.caller_number
                    )
                    self._ensure_call_record()
                    await self._speak(self.assistant.greeting())

                elif event_type == "media":
                    if self._speaking:
                        continue
                    media = event.get("media") or {}
                    payload_b64 = media.get("payload")
                    if not payload_b64:
                        continue
                    raw_audio = base64.b64decode(payload_b64)
                    pcm16 = ulaw_to_pcm16(raw_audio) if self.provider == "twilio" else raw_audio
                    utterance = self.detector.push(pcm16)
                    if utterance is not None:
                        should_end = await self._handle_utterance(utterance)
                        if should_end:
                            await self.ws.close()
                            break

                elif event_type == "stop":
                    break
        except WebSocketDisconnect:
            pass
        except Exception:
            logger.exception("Unexpected error in %s call session %s", self.provider, self.call_id)
        finally:
            await self._finalize()
