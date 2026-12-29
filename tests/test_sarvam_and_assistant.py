import asyncio
import base64
import json

import httpx

from call_agent.assistant import PersonalCallAssistant
from call_agent.audio_utils import pcm16_to_wav
from call_agent.config import Settings
from call_agent.sarvam_client import SarvamClient


def _make_settings(tmp_path, api_key: str = "test-key") -> Settings:
    return Settings(
        owner_name="Arjun",
        assistant_name="Swaram",
        owner_context="In a meeting until 5 PM.",
        default_language="en-IN",
        sarvam_api_key=api_key,
        sarvam_base_url="https://api.sarvam.ai",
        sarvam_stt_model="saaras:v4",
        sarvam_stt_mode="transcribe",
        sarvam_llm_model="sarvam-105b",
        sarvam_tts_model="bulbul:v3",
        sarvam_tts_speaker="shubh",
        sarvam_tts_pace=1.0,
        host="127.0.0.1",
        port=8000,
        public_base_url="",
        webhook_secret="",
        silence_threshold_rms=450,
        silence_duration_sec=1.1,
        min_speech_duration_sec=0.35,
        max_utterance_sec=20.0,
        max_turns_per_call=12,
        telegram_bot_token="",
        telegram_chat_id="",
        whatsapp_notify_mode="none",
        twilio_account_sid="",
        twilio_auth_token="",
        twilio_whatsapp_from="",
        twilio_whatsapp_to="",
        cerebro_api_url="",
        cerebro_api_token="",
        sqlite_db_path=tmp_path / "calls.db",
    )


def test_sarvam_client_requests(tmp_path) -> None:
    seen: list[tuple[str, str, str | None]] = []
    fake_wav = pcm16_to_wav(bytes(320), sample_rate=8000)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), request.headers.get("api-subscription-key")))
        if request.url.path == "/speech-to-text":
            return httpx.Response(200, json={"transcript": "Hello, this is Priya", "language_code": "en-IN"})
        if request.url.path == "/v1/chat/completions":
            payload = json.loads(request.content.decode())
            assert payload["model"] == "sarvam-105b"
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "Hi Priya, how can I help Arjun today?"}}]},
            )
        if request.url.path == "/text-to-speech":
            payload = json.loads(request.content.decode())
            assert payload["speech_sample_rate"] == 8000
            return httpx.Response(200, json={"audios": [base64.b64encode(fake_wav).decode()]})
        return httpx.Response(404)

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = SarvamClient(_make_settings(tmp_path), http_client=http)
            stt = await client.transcribe_wav(fake_wav)
            assert stt.transcript == "Hello, this is Priya"
            assert stt.language_code == "en-IN"
            reply = await client.chat_complete([{"role": "user", "content": stt.transcript}])
            assert "Priya" in reply
            wav = await client.synthesize_wav(reply)
            assert wav.startswith(b"RIFF")

    asyncio.run(run())
    assert len(seen) == 3
    assert all(key == "test-key" for _, _, key in seen)


def test_assistant_fallback_and_heuristic_summary(tmp_path) -> None:
    cfg = _make_settings(tmp_path, api_key="")
    assistant = PersonalCallAssistant(cfg, SarvamClient(cfg))

    async def run() -> None:
        reply = await assistant.respond([], "Hi, this is Karthik. It is urgent about the delivery.", 1)
        assert "name" in reply.lower() or "urgent" in reply.lower()
        summary = await assistant.summarize(
            "+919000011111",
            [
                {"role": "assistant", "text": assistant.greeting()},
                {"role": "caller", "text": "Hi, this is Karthik. It is urgent about the delivery."},
            ],
        )
        assert summary.caller_name == "Karthik"
        assert summary.urgency == "high"
        assert summary.callback_number == "+919000011111"

    asyncio.run(run())
