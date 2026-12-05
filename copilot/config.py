"""Settings: read once from environment variables (and `.env` for local dev).

Real environment variables win over `.env`, so Cloud Run / Secret Manager values
override anything on disk. Secrets are held here but never logged: `__repr__`
masks every field whose name contains "key".
"""
from __future__ import annotations

import os
from dataclasses import dataclass, fields
from functools import lru_cache
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_FILE = ROOT / ".env"


def _bool(v: str | None, default: bool) -> bool:
    if v is None or v.strip() == "":
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def _int(v: str | None, default: int) -> int:
    if v is None or v.strip() == "":
        return default
    return int(v)


@dataclass(frozen=True)
class Settings:
    fast_model: str = "gemini-3.5-flash-lite"
    strong_model: str = "gemini-3.5-flash-lite"
    fallback_key: str = ""
    dev_key: str = ""
    fallback_runs_per_session: int = 3
    fallback_daily_cap: int = 50
    langsmith_tracing: bool = False
    langsmith_api_key: str = ""
    langsmith_project: str = "job-copilot"
    langsmith_hide_inputs: bool = True
    langsmith_hide_outputs: bool = True
    show_trace_link: bool = False
    max_upload_mb: int = 2
    max_jd_chars: int = 20000
    min_jd_chars: int = 300
    fetch_timeout_s: int = 5
    fetch_max_bytes: int = 2_000_000
    compile_timeout_s: int = 20
    max_fact_retries: int = 2
    max_fit_passes: int = 3

    def __repr__(self) -> str:  # never leak keys into logs or tracebacks
        parts = []
        for f in fields(self):
            val = getattr(self, f.name)
            if "key" in f.name and val:
                val = "***"
            parts.append(f"{f.name}={val!r}")
        return f"Settings({', '.join(parts)})"

    __str__ = __repr__


def load_settings(env_file: str | Path | None = DEFAULT_ENV_FILE) -> Settings:
    """Build settings from `env_file` (optional) overlaid with os.environ."""
    file_vals: dict[str, str | None] = {}
    if env_file is not None and Path(env_file).is_file():
        file_vals = dict(dotenv_values(env_file))
    env = {**file_vals, **os.environ}
    g = env.get
    d = Settings()
    return Settings(
        fast_model=(g("GEMINI_FAST_MODEL") or d.fast_model).strip(),
        strong_model=(g("GEMINI_STRONG_MODEL") or d.strong_model).strip(),
        fallback_key=(g("GEMINI_FALLBACK_KEY") or "").strip(),
        dev_key=(g("GEMINI_API_KEY_DEV") or "").strip(),
        fallback_runs_per_session=_int(g("FALLBACK_RUNS_PER_SESSION"), d.fallback_runs_per_session),
        fallback_daily_cap=_int(g("FALLBACK_DAILY_CAP"), d.fallback_daily_cap),
        langsmith_tracing=_bool(g("LANGSMITH_TRACING"), d.langsmith_tracing),
        langsmith_api_key=(g("LANGSMITH_API_KEY") or "").strip(),
        langsmith_project=(g("LANGSMITH_PROJECT") or d.langsmith_project).strip(),
        langsmith_hide_inputs=_bool(g("LANGSMITH_HIDE_INPUTS"), d.langsmith_hide_inputs),
        langsmith_hide_outputs=_bool(g("LANGSMITH_HIDE_OUTPUTS"), d.langsmith_hide_outputs),
        show_trace_link=_bool(g("SHOW_TRACE_LINK"), d.show_trace_link),
        max_upload_mb=_int(g("MAX_UPLOAD_MB"), d.max_upload_mb),
        max_jd_chars=_int(g("MAX_JD_CHARS"), d.max_jd_chars),
        min_jd_chars=_int(g("MIN_JD_CHARS"), d.min_jd_chars),
        fetch_timeout_s=_int(g("FETCH_TIMEOUT_S"), d.fetch_timeout_s),
        fetch_max_bytes=_int(g("FETCH_MAX_BYTES"), d.fetch_max_bytes),
        compile_timeout_s=_int(g("COMPILE_TIMEOUT_S"), d.compile_timeout_s),
        max_fact_retries=_int(g("MAX_FACT_RETRIES"), d.max_fact_retries),
        max_fit_passes=_int(g("MAX_FIT_PASSES"), d.max_fit_passes),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()


settings = get_settings()
