from fastapi.testclient import TestClient

from call_agent.config import Settings
from call_agent.server import create_app


def _test_settings(tmp_path) -> Settings:
    return Settings(
        owner_name="Arjun",
        assistant_name="Swaram",
        owner_context="Busy right now.",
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
        public_base_url="https://example.ngrok-free.app",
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


def test_health_and_twilio_twiml(tmp_path) -> None:
    client = TestClient(create_app(_test_settings(tmp_path)))

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["assistant_name"] == "Swaram"
    assert health.json()["sarvam_configured"] is False

    twiml = client.post("/voice/twilio", data={"From": "+919876543210"})
    assert twiml.status_code == 200
    assert "wss://example.ngrok-free.app/ws/twilio" in twiml.text
    assert "+919876543210" in twiml.text


def test_simulator_end_to_end_persists_call(tmp_path) -> None:
    client = TestClient(create_app(_test_settings(tmp_path)))

    start = client.post("/api/simulate/start", json={"caller_number": "+919111122222"})
    assert start.status_code == 200
    call_id = start.json()["call_id"]

    turn = client.post(
        "/api/simulate/turn",
        json={"call_id": call_id, "message": "Hi, this is Meera calling about tomorrow's demo."},
    )
    assert turn.status_code == 200
    assert turn.json()["turn_count"] == 1

    end = client.post("/api/simulate/end", json={"call_id": call_id})
    assert end.status_code == 200
    summary = end.json()["summary"]
    assert summary["caller_name"] == "Meera"

    calls = client.get("/api/calls")
    assert calls.status_code == 200
    assert len(calls.json()["calls"]) == 1
    assert calls.json()["calls"][0]["call_id"] == call_id
    assert len(calls.json()["calls"][0]["transcript"]) == 3


def test_dashboard_served(tmp_path) -> None:
    client = TestClient(create_app(_test_settings(tmp_path)))
    res = client.get("/")
    assert res.status_code == 200
    assert "Swaram Call Agent" in res.text
