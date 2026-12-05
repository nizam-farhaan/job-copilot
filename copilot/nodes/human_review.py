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
from copilot.latex.escape import escape
from copilot.schemas import ResumeModel, SkillLine
from copilot.services.scoring import (
    augment_text,
    contains_skill,
    display_skill,
    gap_options,
    match_score,
    normalize,
    prominence_score,
    resume_text,
)

OUTPUT_NODES = ["cover_letter", "interview_prep", "recruiter_message"]
ADDITIONAL = "Additional"
DEFAULT_INSTRUCTION = "Tailor the bullets more closely to the job's must-have skills."


def add_user_skills(m: ResumeModel, skills: list[str], allowed: list[str] | None) -> bool:
    """Add skills the user ticked ("I have this") to one 'Additional' skills line.

    Only the user can do this, never the writer. When `allowed` is given (the job's
    missing skills), anything else is ignored. Skills already on the resume are skipped.
    """
    allowed_set = {normalize(a) for a in allowed} if allowed is not None else None
    line = next((s for s in m.skills if s.added_by_user), None)
    have = augment_text("\n".join(", ".join(s.items) for s in m.skills) + "\n" + m.visible_text())
    added = False
    for raw in skills:
        s = normalize(raw)
        if not s or (allowed_set is not None and s not in allowed_set):
            continue
        if contains_skill(have, s):
            continue
        if line is None:
            line = SkillLine(category=ADDITIONAL, items=[], items_raw=[], added_by_user=True)
            m.skills.append(line)
        name = display_skill(s)
        line.items.append(name)
        line.items_raw.append(escape(name))
        have = augment_text(have + "\n" + name)
        added = True
    return added


def apply_decision(resume: ResumeModel, decision: dict,
                   allowed_skills: list[str] | None = None) -> tuple[ResumeModel, bool]:
    """Apply user edits / hides / added skills. Returns (new model, whether anything changed)."""
    m = resume.model_copy(deep=True)
    touched = add_user_skills(m, decision.get("add_skills") or [], allowed_skills)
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
    resume, touched = apply_decision(state["resume"], decision,
                                     allowed_skills=gap_options(state.get("missing") or []))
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
    score, matched, missing = match_score(state["jd"], resume_text(final))
    out["score_after"] = score
    out["prominence_after"] = prominence_score(state["jd"], final)
    # gaps left after the user's additions drive the interview learning plan
    out["matched"], out["missing"] = matched, missing
    return out


def after_review(state: dict):
    if state.get("revision_instruction"):
        return "tailor_writer"
    return OUTPUT_NODES
