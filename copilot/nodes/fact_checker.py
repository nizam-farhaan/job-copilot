"""fact_checker: code checks first, then the fast model on changed, unchecked bullets.

Failed and retries < MAX_FACT_RETRIES -> back in rewrite_ids (only that bullet);
otherwise the bullet reverts to its original text.
"""
from __future__ import annotations

import json

from langchain_core.runnables import RunnableConfig

from copilot.config import settings
from copilot.llm import call_structured, data_block
from copilot.schemas import FactCheckResult, ResumeModel
from copilot.services.checks import check_bullet


def to_check(resume: ResumeModel) -> list[str]:
    return [b.id for b in resume.all_bullets()
            if b.changed and b.fact_status == "unchecked" and not b.edited_by_user
            and b.text != b.original_text]


def run(state: dict, config: RunnableConfig = None) -> dict:  # type: ignore[assignment]
    resume: ResumeModel = state["resume"].model_copy(deep=True)
    retry_counts = dict(state.get("retry_counts") or {})
    jd = state.get("jd")
    ids = to_check(resume)

    failures: dict[str, str] = {}
    llm_ids: list[str] = []
    for bid in ids:
        b = resume.bullet(bid)
        issues = check_bullet(b.original_text, b.text, jd)
        if issues:
            failures[bid] = "; ".join(issues)
        else:
            llm_ids.append(bid)

    if llm_ids:
        pairs = [{"id": i, "original": resume.bullet(i).original_text,
                  "new": resume.bullet(i).text} for i in llm_ids]
        result = call_structured(config, "fast", FactCheckResult, "fact_checker",
                                 pairs=data_block("pairs", json.dumps(pairs, ensure_ascii=False,
                                                                      indent=1)))
        verdicts = {v.id: v for v in result.verdicts}
        for bid in llm_ids:
            v = verdicts.get(bid)
            if v is None:
                failures[bid] = "checker returned no verdict"
            elif not v.passed:
                failures[bid] = v.issue or "unsupported claim"
            else:
                resume.bullet(bid).fact_status = "passed"
                resume.bullet(bid).fact_issue = None

    rewrite_ids: list[str] = []
    for bid, issue in failures.items():
        b = resume.bullet(bid)
        n = retry_counts.get(bid, 0)
        if n < settings.max_fact_retries:
            retry_counts[bid] = n + 1
            b.fact_status, b.fact_issue = "failed", issue
            rewrite_ids.append(bid)
        else:
            b.text, b.changed = b.original_text, False
            b.fact_status, b.fact_issue = "reverted", issue

    return {"resume": resume, "rewrite_ids": rewrite_ids, "retry_counts": retry_counts}


def after_check(state: dict) -> str:
    return "tailor_writer" if state.get("rewrite_ids") else "render"
