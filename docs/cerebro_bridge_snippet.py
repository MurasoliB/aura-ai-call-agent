"""
Sanitized reference snippet for exposing ULTRON Cerebro memory to a Sarvam Voice Agent.
Add this route to your FastAPI cloud_server.py and set SWARAM_TOOL_TOKEN in your host secrets.
"""

from __future__ import annotations

import hmac
import os
import re
from typing import Any, Dict, List, Tuple

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel


class SwaramLookupRequest(BaseModel):
    query: str
    caller_number: str = ""
    top_k: int = 5


# Map English, common misspellings, and Tamil terms to searchable keywords
_SWARAM_SYNONYM_GROUPS: List[Tuple[Tuple[str, ...], Tuple[str, ...]]] = [
    (("phone", "mobile", "contact", "cell", "போன்", "மொபைல்", "நம்பர்"), ("phone", "mobile", "contact")),
    (("gmail", "email", "e-mail", "mail", "ஜிமெயில்", "மெயில்", "இமெயில்"), ("gmail", "email", "mail", "@")),
    (("college mail", "college email", "edu mail", "காலேஜ் மெயில்"), ("college", ".edu", "mail")),
    (("aadhaar", "aadhar", "adhar", "ஆதார்"), ("aadhaar", "aadhar", "adhar")),
    (("apaar", "apar", "abc id", "அப்பார்", "அபார்"), ("apaar", "apar", "abc")),
    (("cgpa", "gpa", "grade", "marks", "percentage", "சிஜிபிஏ", "மார்க்"), ("cgpa", "gpa", "grade", "sem")),
    (("college", "class", "timetable", "break", "lunch", "free", "காலேஜ்", "பிரேக்", "லஞ்ச்"), ("college", "break", "lunch", "timetable", "free")),
]

_STUB_PREFIXES = (
    "sensitive file indexed locally:",
    "file on record in personal folder:",
    "image file stored in personal folder:",
)

_STOPWORDS = {
    "what", "is", "the", "of", "for", "his", "her", "my", "your", "me",
    "give", "tell", "please", "can", "you", "say", "share", "id", "details",
    "என்ன", "சொல்லு", "கொடு", "என்", "உன்",
}


def verify_swaram_auth(x_swaram_token: str | None = Header(default=None)) -> None:
    expected = (os.getenv("SWARAM_TOOL_TOKEN") or "").strip()
    if not expected or not x_swaram_token:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if not hmac.compare_digest(x_swaram_token.strip(), expected):
        raise HTTPException(status_code=401, detail="Invalid token.")


def expand_terms(query: str) -> List[str]:
    q_low = (query or "").strip().lower()
    expanded: List[str] = []
    seen = set()

    def add(term: str) -> None:
        if term and term not in seen:
            seen.add(term)
            expanded.append(term)

    for triggers, targets in _SWARAM_SYNONYM_GROUPS:
        if any(t in q_low for t in triggers):
            for tgt in targets:
                add(tgt)

    for tok in re.findall(r"[a-z0-9@._]+", q_low):
        if len(tok) >= 2 and tok not in _STOPWORDS:
            add(tok)

    return expanded


# Register inside your FastAPI app:
# @app.post("/api/cerebro/swaram-lookup")
# async def cerebro_swaram_lookup(payload: SwaramLookupRequest, _: None = Depends(verify_swaram_auth)):
#     1. Pull all active memories via cerebro.list_all(limit=300, status="active", include_sensitive=True)
#     2. Combine exact substring match + expand_terms() synonym/Tamil matching + hybrid cerebro.recall()
#     3. Deprioritize filename placeholder stubs (_STUB_PREFIXES) and also query cerebro.search_documents()
#     4. Return {"found": bool(answer), "query": query, "answer": " | ".join(snippets)[:1800], ...}
