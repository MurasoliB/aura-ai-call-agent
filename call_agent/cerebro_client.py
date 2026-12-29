from __future__ import annotations

import logging
from typing import Any

import httpx

from .config import Settings

logger = logging.getLogger(__name__)


class CerebroClient:
    """Queries ULTRON's /api/cerebro/swaram-lookup endpoint for personal memory recall."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self._external_client = http_client

    @property
    def configured(self) -> bool:
        return bool(self.settings.cerebro_api_url)

    async def lookup(self, query: str, caller_number: str = "", top_k: int = 3) -> str:
        if not self.configured or not query.strip():
            return ""
        url = f"{self.settings.cerebro_api_url.rstrip('/')}/api/cerebro/swaram-lookup"
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.settings.cerebro_api_token:
            headers["X-Swaram-Token"] = self.settings.cerebro_api_token
            headers["Authorization"] = f"Bearer {self.settings.cerebro_api_token}"
        payload: dict[str, Any] = {
            "query": query.strip(),
            "caller_number": caller_number,
            "top_k": top_k,
        }
        client = self._external_client or httpx.AsyncClient(timeout=10.0)
        should_close = self._external_client is None
        try:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                logger.warning("Cerebro lookup HTTP %s: %s", resp.status_code, resp.text[:200])
                return ""
            data = resp.json()
            return str(data.get("answer") or "").strip()
        except httpx.HTTPError as exc:
            logger.warning("Cerebro lookup failed: %s", exc)
            return ""
        finally:
            if should_close:
                await client.aclose()
