"""interview_prep: strong model -> InterviewPrep -> markdown brief (<= 450 words)."""
from __future__ import annotations

import json

from langchain_core.runnables import RunnableConfig

from copilot.llm import call_structured, data_block
from copilot.nodes.outputs_common import bullets_json, words
from copilot.schemas import InterviewPrep, ResumeModel

MAX_WORDS = 450
LIMITS = {"must_know_topics": 6, "keywords": 10, "stories": 4, "gaps_to_brush_up": 5,
          "questions_to_ask": 4}


def to_markdown(prep: InterviewPrep, resume: ResumeModel, role: str) -> str:
    known = {b.id: b.text for b in resume.all_bullets()}
    lines = [f"# Interview prep: {role}", ""]
    if prep.must_know_topics:
        lines += ["## Must-know topics", *[f"- {t}" for t in prep.must_know_topics], ""]
    if prep.keywords:
        lines += ["## Keywords to use", ", ".join(prep.keywords), ""]
    if prep.stories:
        lines += ["## Your stories"]
        for s in prep.stories:
            src = known.get(s.bullet_id, "")
            lines.append(f"- **{s.prompt}**")
            if src:
                lines.append(f"  - From: _{src}_")
            lines.append(f"  - {s.star_outline}")
        lines.append("")
    if prep.gaps_to_brush_up:
        lines += ["## Brush up on", *[f"- {g}" for g in prep.gaps_to_brush_up], ""]
    if prep.questions_to_ask:
        lines += ["## Questions to ask", *[f"- {q}" for q in prep.questions_to_ask], ""]
    return "\n".join(lines).strip() + "\n"


def fit(prep: InterviewPrep, resume: ResumeModel, role: str) -> str:
    """Apply list limits, then drop items from the longest lists until <= MAX_WORDS."""
    known = {b.id for b in resume.all_bullets()}
    data = prep.model_dump()
    data["stories"] = [s for s in data["stories"] if s["bullet_id"] in known]
    for key, n in LIMITS.items():
        data[key] = data[key][:n]
    p = InterviewPrep.model_validate(data)
    md = to_markdown(p, resume, role)
    order = ["keywords", "must_know_topics", "gaps_to_brush_up", "questions_to_ask", "stories"]
    while words(md) > MAX_WORDS:
        key = max(order, key=lambda k: len(data[k]) - (1 if k == "stories" else 0))
        if len(data[key]) <= 1:
            break
        data[key] = data[key][:-1]
        p = InterviewPrep.model_validate(data)
        md = to_markdown(p, resume, role)
    return md


def run(state: dict, config: RunnableConfig = None) -> dict:  # type: ignore[assignment]
    resume, jd = state["resume"], state["jd"]
    prep = call_structured(
        config, "strong", InterviewPrep, "interview_prep",
        job_analysis=data_block("job_analysis", jd.model_dump_json(indent=1)),
        resume_bullets=bullets_json(resume),
        gaps=data_block("gaps", json.dumps(state.get("missing") or [])),
    )
    return {"interview_prep_md": fit(prep, resume, jd.role)}
