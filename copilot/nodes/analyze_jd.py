"""analyze_jd: fast model -> JDAnalysis, skills normalised to lowercase canonical names.

Code cleanup after the model (the score depends on clean skill lists):
* "A and B" is split into two skills when both sides are short;
* anything longer than MAX_SKILL_WORDS words is not a skill: it moves to keywords.
"""
from __future__ import annotations

import re

from langchain_core.runnables import RunnableConfig

from copilot.llm import call_structured, data_block
from copilot.schemas import JDAnalysis
from copilot.services.scoring import normalize

MAX_SKILL_WORDS = 4
# domain experience / soft-skill phrases are keywords, not matchable skills
NOT_SKILL = re.compile(r"\b(experience|skills?|knowledge|background|familiarity|years?)\b")


def _clean(items: list[str]) -> list[str]:
    return list(dict.fromkeys(n for n in (normalize(i) for i in items) if n))


def split_skills(items: list[str]) -> tuple[list[str], list[str]]:
    """Return (skills, overflow keywords)."""
    skills, overflow = [], []
    for raw in _clean(items):
        parts = [p.strip() for p in re.split(r"\s+and\s+|\s*&\s*", raw) if p.strip()]
        if len(parts) > 1 and all(len(p.split()) <= 3 for p in parts):
            candidates = [normalize(p) for p in parts]
        else:
            candidates = [raw]
        for c in candidates:
            not_a_skill = len(c.split()) > MAX_SKILL_WORDS or NOT_SKILL.search(c)
            (overflow if not_a_skill else skills).append(c)
    return list(dict.fromkeys(skills)), overflow


def analyze(jd_text: str, config: dict | None) -> JDAnalysis:
    jd = call_structured(config, "fast", JDAnalysis, "analyze_jd",
                         job_description=data_block("job_description", jd_text))
    must, extra1 = split_skills(jd.must_have)
    nice, extra2 = split_skills(jd.nice_to_have)
    nice = [s for s in nice if s not in must]
    return jd.model_copy(update={
        "must_have": must, "nice_to_have": nice,
        "keywords": _clean(jd.keywords + extra1 + extra2),
        "role": jd.role.strip(), "company": (jd.company or "").strip() or None,
    })


def run(state: dict, config: RunnableConfig = None) -> dict:  # type: ignore[assignment]
    return {"jd": analyze(state["jd_text"], config)}
