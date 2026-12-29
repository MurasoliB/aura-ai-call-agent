from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv


def _env_str(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return int(raw.strip())


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return float(raw.strip())


@dataclass(frozen=True)
class Settings:
    owner_name: str
    assistant_name: str
    owner_context: str
    default_language: str

    sarvam_api_key: str
    sarvam_base_url: str
    sarvam_stt_model: str
    sarvam_stt_mode: str
    sarvam_llm_model: str
    sarvam_tts_model: str
    sarvam_tts_speaker: str
    sarvam_tts_pace: float

    host: str
    port: int
    public_base_url: str
    webhook_secret: str

    silence_threshold_rms: int
    silence_duration_sec: float
    min_speech_duration_sec: float
    max_utterance_sec: float
    max_turns_per_call: int

    telegram_bot_token: str
    telegram_chat_id: str

    whatsapp_notify_mode: str
    twilio_account_sid: str
    twilio_auth_token: str
    twilio_whatsapp_from: str
    twilio_whatsapp_to: str

    cerebro_api_url: str
    cerebro_api_token: str

    sqlite_db_path: Path

    @property
    def cerebro_configured(self) -> bool:
        return bool(self.cerebro_api_url)

    @property
    def sarvam_configured(self) -> bool:
        return bool(self.sarvam_api_key and self.sarvam_api_key != "your-sarvam-api-key")

    @property
    def telegram_configured(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)

    @property
    def whatsapp_configured(self) -> bool:
        return (
            self.whatsapp_notify_mode.lower() == "twilio"
            and bool(self.twilio_account_sid)
            and bool(self.twilio_auth_token)
            and bool(self.twilio_whatsapp_from)
            and bool(self.twilio_whatsapp_to)
        )


def load_settings(env_path: str | Path | None = None) -> Settings:
    if env_path is not None:
        load_dotenv(env_path, override=False)
    else:
        load_dotenv(override=False)

    return Settings(
        owner_name=_env_str("OWNER_NAME", "the owner"),
        assistant_name=_env_str("ASSISTANT_NAME", "Swaram"),
        owner_context=_env_str(
            "OWNER_CONTEXT",
            "I am currently unavailable to pick up the call. Politely ask for the caller's name, "
            "reason for calling, and urgency. Answer basic questions based on this note and let "
            "them know I will call back soon.",
        ),
        default_language=_env_str("DEFAULT_LANGUAGE", "en-IN"),
        sarvam_api_key=_env_str("SARVAM_API_KEY", ""),
        sarvam_base_url=_env_str("SARVAM_BASE_URL", "https://api.sarvam.ai").rstrip("/"),
        sarvam_stt_model=_env_str("SARVAM_STT_MODEL", "saaras:v4"),
        sarvam_stt_mode=_env_str("SARVAM_STT_MODE", "transcribe"),
        sarvam_llm_model=_env_str("SARVAM_LLM_MODEL", "sarvam-105b"),
        sarvam_tts_model=_env_str("SARVAM_TTS_MODEL", "bulbul:v3"),
        sarvam_tts_speaker=_env_str("SARVAM_TTS_SPEAKER", "shubh"),
        sarvam_tts_pace=_env_float("SARVAM_TTS_PACE", 1.0),
        host=_env_str("HOST", "0.0.0.0"),
        port=_env_int("PORT", 8000),
        public_base_url=_env_str("PUBLIC_BASE_URL", "").rstrip("/"),
        webhook_secret=_env_str("WEBHOOK_SECRET", ""),
        silence_threshold_rms=_env_int("SILENCE_THRESHOLD_RMS", 450),
        silence_duration_sec=_env_float("SILENCE_DURATION_SEC", 1.1),
        min_speech_duration_sec=_env_float("MIN_SPEECH_DURATION_SEC", 0.35),
        max_utterance_sec=_env_float("MAX_UTTERANCE_SEC", 20.0),
        max_turns_per_call=_env_int("MAX_TURNS_PER_CALL", 12),
        telegram_bot_token=_env_str("TELEGRAM_BOT_TOKEN", ""),
        telegram_chat_id=_env_str("TELEGRAM_CHAT_ID", ""),
        whatsapp_notify_mode=_env_str("WHATSAPP_NOTIFY_MODE", "none"),
        twilio_account_sid=_env_str("TWILIO_ACCOUNT_SID", ""),
        twilio_auth_token=_env_str("TWILIO_AUTH_TOKEN", ""),
        twilio_whatsapp_from=_env_str("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886"),
        twilio_whatsapp_to=_env_str("TWILIO_WHATSAPP_TO", ""),
        cerebro_api_url=_env_str("CEREBRO_API_URL", ""),
        cerebro_api_token=_env_str("CEREBRO_API_TOKEN", ""),
        sqlite_db_path=Path(_env_str("SQLITE_DB_PATH", "data/calls.db")),
    )
