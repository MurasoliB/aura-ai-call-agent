from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Any

import httpx

from .config import Settings


class SarvamError(RuntimeError):
    """Raised when a Sarvam AI API call fails."""


class SarvamNotConfiguredError(SarvamError):
    """Raised when SARVAM_API_KEY is missing or still a placeholder."""


@dataclass(frozen=True)
class TranscriptionResult:
    transcript: str
    language_code: str | None = None


class SarvamClient:
    """Async REST client for Sarvam AI STT, LLM chat completions, and TTS."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._external_client = http_client

    @property
    def configured(self) -> bool:
        return self.settings.sarvam_configured

    def _headers(self, json_body: bool = False) -> dict[str, str]:
        if not self.configured:
            raise SarvamNotConfiguredError(
                "SARVAM_API_KEY is not configured. Add your real key to .env."
            )
        headers = {"api-subscription-key": self.settings.sarvam_api_key}
        if json_body:
            headers["Content-Type"] = "application/json"
        return headers

    async def _get_client(self) -> tuple[httpx.AsyncClient, bool]:
        if self._external_client is not None:
            return self._external_client, False
        return httpx.AsyncClient(timeout=30.0), True

    async def transcribe_wav(
        self,
        wav_bytes: bytes,
        language_code: str | None = None,
    ) -> TranscriptionResult:
        """Transcribe short WAV audio via Sarvam AI Saaras STT."""
        url = f"{self.settings.sarvam_base_url}/speech-to-text"
        data: dict[str, str] = {
            "model": self.settings.sarvam_stt_model,
            "mode": self.settings.sarvam_stt_mode,
        }
        if language_code:
            data["language_code"] = language_code

        files = {"file": ("caller.wav", wav_bytes, "audio/wav")}
        client, should_close = await self._get_client()
        try:
            resp = await client.post(url, headers=self._headers(), data=data, files=files)
        except httpx.HTTPError as exc:
            raise SarvamError(f"Sarvam STT request failed: {exc}") from exc
        finally:
            if should_close:
                await client.aclose()

        if resp.status_code >= 400:
            raise SarvamError(f"Sarvam STT HTTP {resp.status_code}: {resp.text[:300]}")

        payload = resp.json()
        transcript = str(payload.get("transcript", "")).strip()
        detected_lang = payload.get("language_code")
        return TranscriptionResult(
            transcript=transcript,
            language_code=str(detected_lang) if detected_lang else language_code,
        )

    async def chat_complete(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.4,
        max_tokens: int = 220,
    ) -> str:
        """Generate a response via Sarvam AI Chat Completions."""
        url = f"{self.settings.sarvam_base_url}/v1/chat/completions"
        body: dict[str, Any] = {
            "model": self.settings.sarvam_llm_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        client, should_close = await self._get_client()
        try:
            resp = await client.post(url, headers=self._headers(json_body=True), json=body)
        except httpx.HTTPError as exc:
            raise SarvamError(f"Sarvam Chat request failed: {exc}") from exc
        finally:
            if should_close:
                await client.aclose()

        if resp.status_code >= 400:
            raise SarvamError(f"Sarvam Chat HTTP {resp.status_code}: {resp.text[:300]}")

        payload = resp.json()
        choices = payload.get("choices") or []
        if not choices:
            raise SarvamError("Sarvam Chat returned no choices.")
        content = choices[0].get("message", {}).get("content", "")
        return str(content).strip()

    async def synthesize_wav(
        self,
        text: str,
        language_code: str | None = None,
        sample_rate: int = 8000,
    ) -> bytes:
        """Synthesize speech as WAV bytes via Sarvam AI Bulbul TTS."""
        url = f"{self.settings.sarvam_base_url}/text-to-speech"
        body: dict[str, Any] = {
            "text": text[:2500],
            "language_code": language_code or self.settings.default_language,
            "model": self.settings.sarvam_tts_model,
            "speaker": self.settings.sarvam_tts_speaker,
            "speech_sample_rate": sample_rate,
            "pace": self.settings.sarvam_tts_pace,
            "speech_audio_codec": "wav",
        }
        client, should_close = await self._get_client()
        try:
            resp = await client.post(url, headers=self._headers(json_body=True), json=body)
        except httpx.HTTPError as exc:
            raise SarvamError(f"Sarvam TTS request failed: {exc}") from exc
        finally:
            if should_close:
                await client.aclose()

        if resp.status_code >= 400:
            raise SarvamError(f"Sarvam TTS HTTP {resp.status_code}: {resp.text[:300]}")

        payload = resp.json()
        audios = payload.get("audios") or []
        if not audios:
            raise SarvamError("Sarvam TTS returned no audio data.")
        return base64.b64decode(audios[0])
