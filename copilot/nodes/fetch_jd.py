"""fetch_jd: the UI pre-flight normally sets jd_text; this node trims and validates it.

If jd_text is empty and a job_url is given (headless runs), it fetches safely.
"""
from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from copilot.config import settings
from copilot.services.fetch import clean_text, safe_fetch


def run(state: dict, config: RunnableConfig = None) -> dict:  # type: ignore[assignment]
    text = (state.get("jd_text") or "").strip()
    errors: list[str] = []
    if not text and state.get("job_url"):
        res = safe_fetch(state["job_url"])
        text = res.text
        if not res.ok:
            errors.append(f"fetch_jd: {res.reason}")
    text = clean_text(text)[: settings.max_jd_chars]
    if len(text) < settings.min_jd_chars:
        errors.append(f"fetch_jd: job description is shorter than {settings.min_jd_chars} "
                      "characters; paste the full text")
    out: dict = {"jd_text": text}
    if errors:
        out["errors"] = errors
    return out
