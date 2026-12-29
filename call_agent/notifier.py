from __future__ import annotations

import logging
from typing import Iterable

import httpx

from .assistant import CallSummary
from .config import Settings

logger = logging.getLogger(__name__)


def format_summary_message(
    *,
    owner_name: str,
    assistant_name: str,
    call_id: str,
    provider: str,
    caller_number: str,
    summary: CallSummary,
    transcript: Iterable[dict[str, str]],
) -> str:
    urgency_tag = {
        "high": "HIGH URGENCY",
        "normal": "Normal",
        "low": "Low",
    }.get(summary.urgency, summary.urgency.upper())

    lines = [
        f"{assistant_name} picked up a forwarded call for {owner_name}",
        f"Caller: {summary.caller_name} ({caller_number or summary.callback_number or 'Unknown'})",
        f"Urgency: {urgency_tag}",
        f"Reason: {summary.reason}",
        f"Summary: {summary.summary}",
    ]
    if summary.action_items:
        lines.append("Next steps:")
        for item in summary.action_items[:4]:
            lines.append(f"- {item}")

    turns = [t for t in transcript if t.get("text")]
    if turns:
        lines.append("")
        lines.append("Transcript snippet:")
        for turn in turns[-6:]:
            label = "Caller" if turn.get("role") == "caller" else assistant_name
            lines.append(f"{label}: {turn['text'][:220]}")

    lines.append("")
    lines.append(f"Ref: {provider} / {call_id}")
    return "\n".join(lines)


class CallNotifier:
    """Delivers post-call summaries to Telegram and optionally WhatsApp (via Twilio)."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._external_client = http_client

    async def _get_client(self) -> tuple[httpx.AsyncClient, bool]:
        if self._external_client is not None:
            return self._external_client, False
        return httpx.AsyncClient(timeout=15.0), True

    async def send_telegram(self, text: str) -> bool:
        if not self.settings.telegram_configured:
            return False
        url = f"https://api.telegram.org/bot{self.settings.telegram_bot_token}/sendMessage"
        payload = {
            "chat_id": self.settings.telegram_chat_id,
            "text": text[:4000],
            "disable_web_page_preview": True,
        }
        client, should_close = await self._get_client()
        try:
            resp = await client.post(url, json=payload)
            if resp.status_code >= 400:
                logger.error("Telegram notification failed: HTTP %s %s", resp.status_code, resp.text[:200])
                return False
            return True
        except httpx.HTTPError as exc:
            logger.error("Telegram notification error: %s", exc)
            return False
        finally:
            if should_close:
                await client.aclose()

    async def send_whatsapp_twilio(self, text: str) -> bool:
        if not self.settings.whatsapp_configured:
            return False
        url = (
            f"https://api.twilio.com/2010-04-01/Accounts/"
            f"{self.settings.twilio_account_sid}/Messages.json"
        )
        data = {
            "From": self.settings.twilio_whatsapp_from,
            "To": self.settings.twilio_whatsapp_to,
            "Body": text[:1500],
        }
        client, should_close = await self._get_client()
        try:
            resp = await client.post(
                url,
                data=data,
                auth=(self.settings.twilio_account_sid, self.settings.twilio_auth_token),
            )
            if resp.status_code >= 400:
                logger.error("Twilio WhatsApp failed: HTTP %s %s", resp.status_code, resp.text[:200])
                return False
            return True
        except httpx.HTTPError as exc:
            logger.error("Twilio WhatsApp error: %s", exc)
            return False
        finally:
            if should_close:
                await client.aclose()

    async def notify_call_summary(
        self,
        *,
        call_id: str,
        provider: str,
        caller_number: str,
        summary: CallSummary,
        transcript: list[dict[str, str]],
    ) -> list[str]:
        message = format_summary_message(
            owner_name=self.settings.owner_name,
            assistant_name=self.settings.assistant_name,
            call_id=call_id,
            provider=provider,
            caller_number=caller_number,
            summary=summary,
            transcript=transcript,
        )
        delivered: list[str] = []
        if await self.send_telegram(message):
            delivered.append("telegram")
        if await self.send_whatsapp_twilio(message):
            delivered.append("whatsapp")
        return delivered
