from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .cerebro_client import CerebroClient
from .config import Settings
from .sarvam_client import SarvamClient, SarvamError

GOODBYE_PATTERNS = re.compile(
    r"\b(bye|goodbye|thank you so much|thanks bye|that'?s all|nothing else|ok bye|okay bye|nandri|dhanyavad|alvida)\b",
    re.IGNORECASE,
)


@dataclass
class CallSummary:
    caller_name: str = "Unknown"
    callback_number: str = ""
    reason: str = "Not specified"
    urgency: str = "normal"
    summary: str = ""
    action_items: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "caller_name": self.caller_name,
            "callback_number": self.callback_number,
            "reason": self.reason,
            "urgency": self.urgency,
            "summary": self.summary,
            "action_items": self.action_items,
        }


def build_system_prompt(settings: Settings) -> str:
    return (
        f"You are {settings.assistant_name}, the personal AI phone assistant for {settings.owner_name}. "
        f"{settings.owner_name} could not pick up the call right now, so the call was forwarded to you.\n"
        f"Owner instructions: {settings.owner_context}\n\n"
        "Rules for this phone call:\n"
        "- Speak naturally, warmly, and concisely in 1 to 2 short sentences suitable for voice playback.\n"
        "- Never use markdown, bullet points, asterisks, emojis, or URLs.\n"
        "- Match the caller's language naturally (English, Tamil, Hindi, Tanglish, Hinglish, etc.).\n"
        "- Early in the call, politely ask for the caller's name and the reason they are calling.\n"
        "- Answer simple questions only from the owner instructions above; never invent private facts or promises.\n"
        "- Once you know their name, reason, and whether it is urgent, confirm you will notify "
        f"{settings.owner_name} right away and close politely."
    )


def build_greeting(settings: Settings) -> str:
    return (
        f"Hello, this is {settings.assistant_name}, {settings.owner_name}'s assistant. "
        f"{settings.owner_name} couldn't pick up right now. May I know your name and how I can help?"
    )


def _strip_json_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _heuristic_summary(caller_number: str, transcript: list[dict[str, str]]) -> CallSummary:
    caller_lines = [m["text"] for m in transcript if m.get("role") == "caller" and m.get("text")]
    joined = " ".join(caller_lines).strip()

    name_match = re.search(
        r"(?i:\b(?:this is|i am|i'm|my name is)\s+)([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)",
        joined,
    )
    caller_name = name_match.group(1).strip() if name_match else "Unknown"

    urgency = "high" if re.search(r"\b(urgent|emergency|asap|immediately|important)\b", joined, re.IGNORECASE) else "normal"
    reason = caller_lines[-1][:140] if caller_lines else "Caller hung up without leaving a message."
    summary = (
        f"Caller ({caller_name}) said: {joined[:280]}"
        if joined
        else "No caller speech was captured."
    )
    action = f"Call back {caller_number}" if caller_number else "Review call log and follow up"
    return CallSummary(
        caller_name=caller_name,
        callback_number=caller_number,
        reason=reason,
        urgency=urgency,
        summary=summary,
        action_items=[action],
    )


def _fallback_reply(settings: Settings, user_text: str, turn_count: int) -> str:
    if GOODBYE_PATTERNS.search(user_text):
        return (
            f"Thank you for calling! I'll pass your message to {settings.owner_name} right away. "
            "Have a great day."
        )
    if turn_count <= 1:
        return (
            f"Got it, thanks for sharing that. Could you please tell me your name and whether "
            f"this is urgent so I can update {settings.owner_name}?"
        )
    return (
        f"Thank you, I've noted everything down for {settings.owner_name}. "
        "They will get back to you as soon as possible. Is there anything else?"
    )


class PersonalCallAssistant:
    """Manages per-call dialogue state, Sarvam LLM turns, and post-call summaries."""

    def __init__(
        self,
        settings: Settings,
        sarvam: SarvamClient,
        cerebro: CerebroClient | None = None,
    ) -> None:
        self.settings = settings
        self.sarvam = sarvam
        self.cerebro = cerebro

    def greeting(self) -> str:
        return build_greeting(self.settings)

    def should_end_call(self, caller_text: str, turn_count: int) -> bool:
        if turn_count >= self.settings.max_turns_per_call:
            return True
        return bool(turn_count >= 2 and GOODBYE_PATTERNS.search(caller_text))

    async def respond(
        self,
        transcript: list[dict[str, str]],
        caller_text: str,
        turn_count: int,
        caller_number: str = "",
    ) -> str:
        cerebro_context = ""
        if self.cerebro is not None and self.cerebro.configured:
            cerebro_context = await self.cerebro.lookup(caller_text, caller_number=caller_number)

        system_prompt = build_system_prompt(self.settings)
        if cerebro_context:
            system_prompt += (
                f"\n\nRelevant facts from {self.settings.owner_name}'s Cerebro memory:\n"
                f"{cerebro_context}\n"
                "Use these exact facts to answer the caller accurately and concisely."
            )

        messages: list[dict[str, str]] = [
            {"role": "system", "content": system_prompt}
        ]
        for entry in transcript[-12:]:
            role = "user" if entry["role"] == "caller" else "assistant"
            messages.append({"role": role, "content": entry["text"]})
        messages.append({"role": "user", "content": caller_text})

        if not self.sarvam.configured:
            if cerebro_context:
                return f"Here is what I found from {self.settings.owner_name}'s Cerebro: {cerebro_context[:260]}"
            return _fallback_reply(self.settings, caller_text, turn_count)

        try:
            reply = await self.sarvam.chat_complete(messages, temperature=0.4, max_tokens=160)
            cleaned = re.sub(r"[*_`#]+", "", reply).strip()
            return cleaned or _fallback_reply(self.settings, caller_text, turn_count)
        except SarvamError:
            return _fallback_reply(self.settings, caller_text, turn_count)

    async def summarize(
        self,
        caller_number: str,
        transcript: list[dict[str, str]],
    ) -> CallSummary:
        if not transcript or not any(t.get("role") == "caller" for t in transcript):
            return CallSummary(
                caller_name="Unknown",
                callback_number=caller_number,
                reason="Caller hung up without speaking.",
                urgency="low",
                summary="Missed/forwarded call ended before the caller left a message.",
                action_items=[f"Check missed call from {caller_number or 'unknown caller'}"],
            )

        if not self.sarvam.configured:
            return _heuristic_summary(caller_number, transcript)

        convo_text = "\n".join(
            f"{t['role'].upper()}: {t['text']}" for t in transcript if t.get("text")
        )
        prompt = (
            "Extract a concise call summary from this phone call transcript as strict JSON only "
            "with keys: caller_name (string), callback_number (string), reason (string), "
            "urgency (one of: low, normal, high), summary (1-2 sentences string), "
            "action_items (array of short strings).\n\n"
            f"Known caller number: {caller_number or 'unknown'}\n"
            f"Transcript:\n{convo_text}"
        )
        try:
            raw = await self.sarvam.chat_complete(
                messages=[
                    {
                        "role": "system",
                        "content": "You return only valid JSON without markdown or extra commentary.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
                max_tokens=260,
            )
            data = json.loads(_strip_json_fences(raw))
            urgency = str(data.get("urgency", "normal")).lower()
            if urgency not in {"low", "normal", "high"}:
                urgency = "normal"
            action_items = data.get("action_items") or []
            if not isinstance(action_items, list):
                action_items = [str(action_items)]
            return CallSummary(
                caller_name=str(data.get("caller_name") or "Unknown").strip(),
                callback_number=str(data.get("callback_number") or caller_number).strip(),
                reason=str(data.get("reason") or "Not specified").strip(),
                urgency=urgency,
                summary=str(data.get("summary") or "").strip(),
                action_items=[str(item).strip() for item in action_items if str(item).strip()],
            )
        except (SarvamError, json.JSONDecodeError, TypeError, ValueError):
            return _heuristic_summary(caller_number, transcript)
