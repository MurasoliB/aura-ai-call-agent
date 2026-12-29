from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from .assistant import PersonalCallAssistant
from .cerebro_client import CerebroClient
from .config import Settings, load_settings
from .notifier import CallNotifier
from .sarvam_client import SarvamClient
from .store import CallStore
from .telephony import CallStreamSession, build_twilio_stream_twiml

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class SimulateStartRequest(BaseModel):
    caller_number: str = Field(default="+919876543210")


class SimulateTurnRequest(BaseModel):
    call_id: str
    message: str


class SimulateEndRequest(BaseModel):
    call_id: str


def _resolve_ws_url(request: Request, settings: Settings, path: str) -> str:
    if settings.public_base_url:
        base = settings.public_base_url
        if base.startswith("https://"):
            return "wss://" + base[len("https://") :] + path
        if base.startswith("http://"):
            return "ws://" + base[len("http://") :] + path
        return base + path
    host = request.headers.get("host", f"localhost:{settings.port}")
    forwarded_proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    scheme = "wss" if forwarded_proto == "https" else "ws"
    return f"{scheme}://{host}{path}"


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or load_settings()
    sarvam = SarvamClient(cfg)
    cerebro = CerebroClient(cfg)
    assistant = PersonalCallAssistant(cfg, sarvam, cerebro=cerebro)
    store = CallStore(cfg.sqlite_db_path)
    notifier = CallNotifier(cfg)

    app = FastAPI(title=f"{cfg.assistant_name} Call Agent", version="1.0.0")
    app.state.settings = cfg
    app.state.sarvam = sarvam
    app.state.assistant = assistant
    app.state.store = store
    app.state.notifier = notifier

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "assistant_name": cfg.assistant_name,
            "owner_name": cfg.owner_name,
            "default_language": cfg.default_language,
            "sarvam_configured": cfg.sarvam_configured,
            "cerebro_configured": cfg.cerebro_configured,
            "telegram_configured": cfg.telegram_configured,
            "whatsapp_configured": cfg.whatsapp_configured,
            "models": {
                "stt": cfg.sarvam_stt_model,
                "llm": cfg.sarvam_llm_model,
                "tts": cfg.sarvam_tts_model,
                "speaker": cfg.sarvam_tts_speaker,
            },
        }

    @app.post("/voice/twilio")
    async def voice_twilio(request: Request) -> Response:
        form = await request.form()
        caller = str(form.get("From", "Unknown"))
        ws_url = _resolve_ws_url(request, cfg, "/ws/twilio")
        twiml = build_twilio_stream_twiml(ws_url, caller_number=caller)
        return Response(content=twiml, media_type="application/xml")

    @app.get("/voice/exotel")
    async def voice_exotel(request: Request) -> dict[str, str]:
        """Return the WebSocket URL to configure inside Exotel's Voicebot / Stream applet."""
        return {
            "websocket_url": _resolve_ws_url(request, cfg, "/ws/exotel"),
            "audio_format": "pcm16_8khz_mono_base64",
        }

    @app.websocket("/ws/twilio")
    async def ws_twilio(websocket: WebSocket) -> None:
        session = CallStreamSession(
            websocket=websocket,
            provider="twilio",
            settings=cfg,
            sarvam=sarvam,
            assistant=assistant,
            store=store,
            notifier=notifier,
        )
        await session.run()

    @app.websocket("/ws/exotel")
    async def ws_exotel(websocket: WebSocket) -> None:
        session = CallStreamSession(
            websocket=websocket,
            provider="exotel",
            settings=cfg,
            sarvam=sarvam,
            assistant=assistant,
            store=store,
            notifier=notifier,
        )
        await session.run()

    @app.get("/api/calls")
    async def list_calls(limit: int = 50) -> dict[str, Any]:
        return {"calls": store.list_calls(limit=max(1, min(limit, 200)))}

    @app.get("/api/calls/{call_id}")
    async def get_call(call_id: str) -> dict[str, Any]:
        record = store.get_call(call_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Call not found")
        return record

    @app.post("/api/simulate/start")
    async def simulate_start(payload: SimulateStartRequest) -> dict[str, Any]:
        call_id = f"sim-{uuid.uuid4().hex[:10]}"
        greeting = assistant.greeting()
        store.create_call(call_id, "simulator", payload.caller_number, cfg.default_language)
        store.append_turn(call_id, "assistant", greeting, cfg.default_language)
        return {
            "call_id": call_id,
            "assistant_message": greeting,
            "sarvam_configured": cfg.sarvam_configured,
        }

    @app.post("/api/simulate/turn")
    async def simulate_turn(payload: SimulateTurnRequest) -> dict[str, Any]:
        record = store.get_call(payload.call_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Simulated call not found")
        text = payload.message.strip()
        if not text:
            raise HTTPException(status_code=400, detail="Message cannot be empty")

        prior_transcript = record["transcript"]
        turn_count = sum(1 for t in prior_transcript if t.get("role") == "caller") + 1
        store.append_turn(payload.call_id, "caller", text, record.get("language_code"))
        reply = await assistant.respond(
            prior_transcript,
            text,
            turn_count,
            caller_number=record.get("caller_number", ""),
        )
        store.append_turn(payload.call_id, "assistant", reply, record.get("language_code"))
        should_end = assistant.should_end_call(text, turn_count)
        return {
            "call_id": payload.call_id,
            "assistant_message": reply,
            "should_end": should_end,
            "turn_count": turn_count,
        }

    @app.post("/api/simulate/end")
    async def simulate_end(payload: SimulateEndRequest) -> dict[str, Any]:
        record = store.get_call(payload.call_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Simulated call not found")
        summary = await assistant.summarize(record["caller_number"], record["transcript"])
        channels = await notifier.notify_call_summary(
            call_id=payload.call_id,
            provider=record["provider"],
            caller_number=record["caller_number"],
            summary=summary,
            transcript=record["transcript"],
        )
        store.finalize_call(payload.call_id, summary.to_dict(), channels)
        return {
            "call_id": payload.call_id,
            "summary": summary.to_dict(),
            "notified_channels": channels,
        }

    @app.post("/api/test-telegram")
    async def test_telegram() -> JSONResponse:
        if not cfg.telegram_configured:
            return JSONResponse(
                status_code=400,
                content={
                    "ok": False,
                    "error": "Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env first.",
                },
            )
        sent = await notifier.send_telegram(
            f"Test alert from {cfg.assistant_name}: Telegram notifications are connected for {cfg.owner_name}."
        )
        return JSONResponse(
            status_code=200 if sent else 502,
            content={"ok": sent},
        )

    return app


app = create_app()
