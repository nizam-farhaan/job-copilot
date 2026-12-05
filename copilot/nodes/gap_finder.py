"""gap_finder: code only. Score before, matched / missing skills, and the first rewrite set."""
from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from copilot.services.scoring import match_score, prominence_score, resume_text


def run(state: dict, config: RunnableConfig = None) -> dict:  # type: ignore[assignment]
    resume, jd = state["resume"], state["jd"]
    score, matched, missing = match_score(jd, resume_text(resume))
    return {
        "score_before": score,
        "prominence_before": prominence_score(jd, resume),
        "matched": matched,
        "missing": missing,
        "rewrite_ids": [b.id for b in resume.visible_bullets() if not b.edited_by_user],
        "retry_counts": {},
    }
