"""Gemini key handling: shared fallback key limits, key check, friendly errors.

The user's own key lives only in session memory and is never logged.
"""
from __future__ import annotations

import datetime as _dt
import threading
from typing import MutableMapping

from copilot.config import settings

_lock = threading.Lock()
_daily = {"date": None, "count": 0}      # per instance, per UTC day


def shared_key() -> str:
    """The shared key: GEMINI_FALLBACK_KEY in production; the dev key locally."""
    return settings.fallback_key or settings.dev_key


def reserve_fallback_run(session_state: MutableMapping) -> tuple[bool, str | None]:
    """Count one run on the shared key. Call once per 'Tailor my resume' click."""
    used = int(session_state.get("fallback_runs", 0))
    if used >= settings.fallback_runs_per_session:
        return False, (f"You've used the {settings.fallback_runs_per_session} free runs for this "
                       "session. Add your own Gemini key to keep going (it's free at "
                       "aistudio.google.com).")
    today = _dt.datetime.now(_dt.timezone.utc).date().isoformat()
    with _lock:
        if _daily["date"] != today:
            _daily["date"], _daily["count"] = today, 0
        if _daily["count"] >= settings.fallback_daily_cap:
            return False, ("The shared key has reached today's limit. Add your own Gemini key "
                           "to keep going.")
        _daily["count"] += 1
    session_state["fallback_runs"] = used + 1
    return True, None


def _reset_daily_for_tests() -> None:
    with _lock:
        _daily["date"], _daily["count"] = None, 0


def friendly_error(exc: BaseException, key_source: str) -> str:
    """Map a Gemini / runtime error to a short message. Never includes the key."""
    text = f"{type(exc).__name__}: {exc}".lower()
    if "429" in text or "resource_exhausted" in text or "quota" in text or "rate limit" in text:
        if key_source == "user":
            return "Your Gemini key hit its limit. Wait a minute or try again later."
        return "Shared key is busy, add your own key."
    if ("api key not valid" in text or "api_key_invalid" in text or "permission_denied" in text
            or "401" in text or "403" in text or "unauthenticated" in text):
        return "That Gemini key was rejected. Check it in Google AI Studio and paste it again."
    if "not found" in text and "model" in text:
        return "The configured Gemini model was not found. Check GEMINI_FAST_MODEL / GEMINI_STRONG_MODEL."
    if "timeout" in text or "deadline" in text:
        return "Gemini took too long to answer. Please try again."
    return f"Something went wrong ({type(exc).__name__}). Please try again."


def validate_key(api_key: str, llm_factory=None) -> tuple[bool, str | None]:
    """One tiny call to check a user's key before a run."""
    if not api_key.strip():
        return False, "Paste a Gemini API key, or leave it empty to use the shared key."
    try:
        if llm_factory is not None:
            return True, None
        from copilot.llm import get_llm
        get_llm("fast", api_key.strip()).invoke("Reply with OK.")
        return True, None
    except Exception as exc:  # noqa: BLE001 - shown to the user as a message, not a trace
        return False, friendly_error(exc, "user")
