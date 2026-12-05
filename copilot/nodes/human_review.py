"""human_review: pause with interrupt(); apply the ReviewDecision on resume.

LangGraph re-runs this node from the top on resume, so nothing before
interrupt() may have side effects.
"""
from __future__ import annotations

import re

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from copilot.latex.compile import compile_tex
from copilot.latex.render import render_resume
from copilot.schemas import ResumeModel
from copilot.services.scoring import match_score, prominence_score, resume_text

OUTPUT_NODES = ["cover_letter", "interview_prep", "recruiter_message"]
DEFAULT_INSTRUCTION = "Tailor the bullets more closely to the job's must-have skills."


def apply_decision(resume: ResumeModel, decision: dict) -> tuple[ResumeModel, bool]:
    """Apply user edits / hides. Returns (new model, whether anything changed)."""
    m = resume.model_copy(deep=True)
    touched = False
    for bid, text in (decision.get("edits") or {}).items():
        try:
            b = m.bullet(bid)
        except KeyError:
            continue
        text = re.sub(r"\s+", " ", text or "").strip()
        if not text or text == b.text:
            continue
        b.text = text
        b.edited_by_user = True
        b.changed = True
        b.fact_status = "passed"         # user edits are trusted: the user owns their facts
        b.fact_issue = None
        touched = True
    for bid in decision.get("hide") or []:
        try:
            b = m.bullet(bid)
        except KeyError:
            continue
        if not b.hidden:
            b.hidden, touched = True, True
    for bid in decision.get("unhide") or []:
        try:
            b = m.bullet(bid)
        except KeyError:
            continue
        if b.hidden:
            b.hidden, touched = False, True
    return m, touched


def run(state: dict, config: RunnableConfig = None) -> dict:  # type: ignore[assignment]
    decision = interrupt({"stage": "review"}) or {}
    resume, touched = apply_decision(state["resume"], decision)
    out: dict = {"resume": resume}

    if decision.get("action") == "revise":
        out["revision_instruction"] = (decision.get("instruction") or "").strip() or DEFAULT_INSTRUCTION
        out["rewrite_ids"] = [b.id for b in resume.visible_bullets() if not b.edited_by_user]
        out["retry_counts"] = {}
        return out

    # approve: the final PDF must show the user's own edits, so re-render if needed
    out["revision_instruction"] = None
    if touched:
        compiler = ((config or {}).get("configurable") or {}).get("compiler") or compile_tex
        try:
            res = render_resume(resume, compiler=compiler)
            out.update({"tex": res.tex, "pdf": res.pdf, "page_count": res.page_count,
                        "render_notes": res.notes, "resume": res.model})
        except RuntimeError as exc:
            out["errors"] = [f"render: {exc}"]
    final = out["resume"]
    out["score_after"] = match_score(state["jd"], resume_text(final))[0]
    out["prominence_after"] = prominence_score(state["jd"], final)
    return out


def after_review(state: dict):
    if state.get("revision_instruction"):
        return "tailor_writer"
    return OUTPUT_NODES
