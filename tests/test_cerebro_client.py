import asyncio
import json

import httpx

from call_agent.assistant import PersonalCallAssistant
from call_agent.cerebro_client import CerebroClient
from call_agent.config import Settings
from call_agent.sarvam_client import SarvamClient


def _make_settings(tmp_path, cerebro_url: str = "http://127.0.0.1:7860") -> Settings:
    return Settings(
        owner_name="Murasoli",
        assistant_name="Swaram",
        owner_context="Answer clearly.",
        default_language="en-IN",
        sarvam_api_key="",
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
        cerebro_api_url=cerebro_url,
        cerebro_api_token="demo-token",
        sqlite_db_path=tmp_path / "calls.db",
    )


def test_cerebro_client_and_assistant_recall(tmp_path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/cerebro/swaram-lookup"
        assert request.headers.get("X-Swaram-Token") == "demo-token"
        body = json.loads(request.content.decode())
        assert "APAAR" in body["query"]
        return httpx.Response(
            200,
            json={"found": True, "answer": "APAAR ID is TEST-1234-5678"},
        )

    cfg = _make_settings(tmp_path)

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            cerebro = CerebroClient(cfg, http_client=http)
            assistant = PersonalCallAssistant(cfg, SarvamClient(cfg), cerebro=cerebro)
            reply = await assistant.respond([], "Tell me my APAAR ID", 1, caller_number="+919000000001")
            assert "TEST-1234-5678" in reply

    asyncio.run(run())
