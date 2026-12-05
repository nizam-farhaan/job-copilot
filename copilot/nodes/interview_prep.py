"""interview_prep: strong model -> InterviewPrep -> markdown.

Two parts:
* the one-page brief (topics, keywords, stories, brush-up, questions), <= 450 words;
* a learning plan for job skills the resume doesn't show and the user didn't add
  (owner, 2026-12-06), at most 5 skills, must-haves first, <= 350 words.
"""
from __future__ import annotations

import json

from langchain_core.runnables import RunnableConfig

from copilot.llm import call_structured, data_block
from copilot.nodes.outputs_common import bullets_json, words
from copilot.schemas import InterviewPrep, JDAnalysis, LearningItem, ResumeModel
from copilot.services.scoring import display_skill, normalize

MAX_WORDS = 450
MAX_PLAN_WORDS = 350
MAX_PLAN_ITEMS = 5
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


def plan_markdown(items: list[LearningItem]) -> str:
    if not items:
        return ""
    lines = ["## Learning plan: skills to build before the interview",
             "_These are on the job post but not on your resume. Study them; don't claim them._",
             ""]
    for it in items:
        lines.append(f"### {display_skill(it.skill)}")
        lines.append(f"- **Why:** {it.why_it_matters}")
        if it.study:
            lines.append(f"- **Study:** {'; '.join(it.study)}")
        lines.append(f"- **Practice:** {it.practice_task}")
        lines.append(f"- **Say:** \"{it.how_to_talk_about_it.strip(chr(34))}\"")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def fit_plan(prep: InterviewPrep, gaps: list[str]) -> str:
    """Keep plan items for real gaps only (order of `gaps`), cap count and words."""
    wanted = [normalize(g) for g in gaps]
    by_skill: dict[str, LearningItem] = {}
    for it in prep.learning_plan:
        key = normalize(it.skill)
        match = next((g for g in wanted if key == g or key in g.split(" or ") or g in key), None)
        if match and match not in by_skill:
            by_skill[match] = it
    items = [by_skill[g] for g in wanted if g in by_skill][:MAX_PLAN_ITEMS]
    for it in items:
        it.study = it.study[:3]
    md = plan_markdown(items)
    while items and words(md) > MAX_PLAN_WORDS:
        items = items[:-1]
        md = plan_markdown(items)
    return md


def fit(prep: InterviewPrep, resume: ResumeModel, role: str) -> str:
    """Apply list limits, then drop items from the longest lists until <= MAX_WORDS."""
    known = {b.id for b in resume.all_bullets()}
    data = prep.model_dump()
    data["learning_plan"] = []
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


def gaps_payload(jd: JDAnalysis, missing: list[str]) -> tuple[str, list[str]]:
    """Missing skills, must-haves first, tagged with importance."""
    must = {normalize(s) for s in jd.must_have}
    ordered = sorted(missing, key=lambda s: 0 if normalize(s) in must else 1)
    items = [{"skill": s, "importance": "must have" if normalize(s) in must else "nice to have"}
             for s in ordered]
    return data_block("gaps", json.dumps(items, ensure_ascii=False)), ordered


def run(state: dict, config: RunnableConfig = None) -> dict:  # type: ignore[assignment]
    resume, jd = state["resume"], state["jd"]
    gaps_block, gaps = gaps_payload(jd, state.get("missing") or [])
    prep = call_structured(
        config, "strong", InterviewPrep, "interview_prep",
        job_analysis=data_block("job_analysis", jd.model_dump_json(indent=1)),
        resume_bullets=bullets_json(resume),
        gaps=gaps_block,
    )
    md = fit(prep, resume, jd.role)
    plan = fit_plan(prep, gaps)
    return {"interview_prep_md": md + ("\n" + plan if plan else "")}
