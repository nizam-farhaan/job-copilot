"""Deterministic offline stand-in for Gemini.

Used by tests and `run_headless.py --fake` through
config["configurable"]["llm_factory"]. Each schema has a default heuristic
handler; tests can override any handler. Handlers receive the message list and
return a schema instance (or a dict).
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable

from copilot.schemas import (
    CoverLetter,
    EditPlan,
    ExtractedEntry,
    ExtractedResume,
    ExtractedSkill,
    FactCheckResult,
    FactVerdict,
    InterviewPrep,
    JDAnalysis,
    LearningItem,
    RecruiterMessage,
    Story,
)
from copilot.services.scoring import augment_text, contains_skill, normalize

Handler = Callable[[list], Any]

VOCAB = [
    "python", "java", "go", "javascript", "typescript", "c++", "c#", "sql", "postgresql",
    "mysql", "redis", "kafka", "docker", "kubernetes", "helm", "terraform", "aws",
    "google cloud", "azure", "react", "flask", "fastapi", "django", "spring boot", "celery",
    "git", "grpc", "prometheus", "grafana", "pandas", "numpy", "matplotlib", "excel",
    "power bi or tableau", "power bi", "tableau", "snowflake or bigquery", "statistics",
    "rest api design", "machine learning", "go or java", "kafka or another message queue",
    "react or another modern javascript framework", "postgresql / sql",
]


def tag(messages: list, name: str) -> str:
    """Content of <name>...</name> in the human (data) messages only."""
    text = "\n".join(str(c) for role, c in messages if role != "system")
    m = re.search(rf"<{name}>\n?(.*?)\n?</{name}>", text, re.S)
    return m.group(1) if m else ""


def tag_json(messages: list, name: str, default: Any = None) -> Any:
    raw = tag(messages, name)
    try:
        return json.loads(raw) if raw.strip() else default
    except json.JSONDecodeError:
        return default


# ------------------------------------------------------------------ defaults
def default_jd(messages: list) -> JDAnalysis:
    text = tag(messages, "job_description")
    low = text.lower()
    cut = min([i for i in (low.find("nice to have"), low.find("good to have"),
                           low.find("bonus")) if i != -1] or [len(low)])
    aug_must, aug_all = augment_text(text[:cut]), augment_text(text)
    must, nice = [], []
    for s in VOCAB:
        if contains_skill(aug_must, s):
            must.append(s)
        elif contains_skill(aug_all, s):
            nice.append(s)
    first = text.strip().splitlines()[0] if text.strip() else "Role"
    role, _, rest = first.partition(" — ")
    company = rest.split(",")[0].split("(")[0].strip() or None
    return JDAnalysis(role=role.strip(), company=company, seniority=None,
                      must_have=must, nice_to_have=nice, keywords=[],
                      responsibilities=[])


_DATES_PAREN = re.compile(r"\s*\(([^)]*\d{4}[^)]*)\)\s*$")
_DATES_TAIL = re.compile(r",?\s*(\d{4}\s*[–\-]+\s*(?:\d{4}|Present))\s*$")


def _split_dates(line: str) -> tuple[str, str]:
    for rx in (_DATES_PAREN, _DATES_TAIL):
        m = rx.search(line)
        if m:
            return line[:m.start()].strip(), m.group(1).strip()
    return line.strip(), ""


def default_extract(messages: list) -> ExtractedResume:
    lines = [ln.rstrip() for ln in tag(messages, "resume").splitlines()]
    lines = [ln for ln in lines if ln.strip()]
    name = lines[0].strip().title() if lines else "Candidate"
    contacts = [c.strip() for c in lines[1].split("|")] if len(lines) > 1 else []
    email = next((c for c in contacts if "@" in c), "")
    phone = next((c for c in contacts if re.fullmatch(r"\+?[\d\s()-]{7,}", c)), "")
    links = [c for c in contacts if c not in (email, phone)]
    entries: list[ExtractedEntry] = []
    skills: list[ExtractedSkill] = []
    section = ""
    for ln in lines[2:]:
        s = ln.strip()
        if re.fullmatch(r"[A-Z][A-Z &/]+", s):
            section = s
            continue
        sec = section.lower()
        bullet = re.match(r"^[-*\u2022\u00b7\x7f]\s*(.+)$", s)
        if bullet:
            if entries:
                entries[-1].bullets.append(bullet.group(1).strip())
            continue
        if "skill" in sec:
            cat, _, items = s.partition(":")
            if items:
                skills.append(ExtractedSkill(category=cat.strip(),
                                             items=[i.strip() for i in items.split(",") if i.strip()]))
            continue
        head, dates = _split_dates(s)
        if "project" in sec:
            pname, _, tech = head.partition("|")
            entries.append(ExtractedEntry(kind="project", section=section, title=pname.strip(),
                                          tech=[t.strip() for t in tech.split(",") if t.strip()],
                                          dates=dates))
            continue
        left, _, right = head.partition(" — ")
        if "education" in sec:
            entries.append(ExtractedEntry(kind="education", section=section, title=right.strip(),
                                          organization=left.strip(), dates=dates))
        else:
            org, _, loc = right.partition(",")
            entries.append(ExtractedEntry(kind="experience", section=section, title=left.strip(),
                                          organization=org.strip(), location=loc.strip(),
                                          dates=dates))
    return ExtractedResume(name=name, phone=phone, email=email, links=links, entries=entries,
                           skills=skills)


_SYNONYMS = {"Developed": "Built", "Built": "Developed", "Wrote": "Developed",
             "Explored": "Investigated", "Implemented": "Delivered", "Designed": "Architected",
             "Created": "Built", "Used": "Applied", "Prepared": "Produced"}


def default_edit_plan(messages: list) -> EditPlan:
    bullets = tag_json(messages, "bullets_to_rewrite", []) or []
    jd = tag_json(messages, "job_analysis", {}) or {}
    skills = [normalize(s) for s in jd.get("must_have", []) + jd.get("nice_to_have", [])]
    edits, log = [], []
    for b in bullets:
        text = b.get("original_text") or b.get("text", "")
        aug = augment_text(text)
        hits = sum(1 for s in skills if contains_skill(aug, s))
        first, _, rest = text.partition(" ")
        new = f"{_SYNONYMS[first]} {rest}" if first in _SYNONYMS and rest else None
        edits.append({"id": b["id"], "new_text": new, "hide": False,
                      "relevance": round(min(1.0, 0.3 + 0.2 * hits), 2)})
        if new:
            log.append(f"{b['id']}: reworded opening verb")
    return EditPlan(bullet_edits=edits, entry_order=[], skills_order=[], project_tech_order=[],
                    change_log=log)


def default_fact_check(messages: list) -> FactCheckResult:
    pairs = tag_json(messages, "pairs", []) or []
    return FactCheckResult(verdicts=[FactVerdict(id=p["id"], passed=True, issue=None)
                                     for p in pairs])


def default_cover_letter(messages: list) -> CoverLetter:
    jd = tag_json(messages, "job_analysis", {}) or {}
    role = jd.get("role", "this role")
    return CoverLetter(greeting="Dear Hiring Team,", paragraphs=[
        f"I am applying for the {role} position.",
        "My experience matches the work described in your posting.",
        "Thank you for your time and consideration.",
    ])


def default_interview_prep(messages: list) -> InterviewPrep:
    bullets = tag_json(messages, "resume_bullets", []) or []
    stories = [Story(bullet_id=b["id"], prompt="Tell me about this work.",
                     star_outline="Situation, task, action, result.") for b in bullets[:2]]
    gaps = [g["skill"] if isinstance(g, dict) else g for g in (tag_json(messages, "gaps", []) or [])]
    plan = [LearningItem(skill=g, why_it_matters=f"The job lists {g}.",
                         study=[f"{g} fundamentals", f"{g} in practice"],
                         practice_task=f"Build a small demo that uses {g}.",
                         how_to_talk_about_it=f"I'm currently learning {g}.") for g in gaps]
    return InterviewPrep(must_know_topics=["system design basics"], keywords=["ownership"],
                         stories=stories, gaps_to_brush_up=[],
                         questions_to_ask=["What does success look like in 90 days?"],
                         learning_plan=plan)


def default_recruiter_message(messages: list) -> RecruiterMessage:
    jd = tag_json(messages, "job_analysis", {}) or {}
    return RecruiterMessage(subject=f"Application: {jd.get('role', 'the role')}",
                            body="Hi, I applied for this role and would love to talk.")


DEFAULTS: dict[str, Handler] = {
    "JDAnalysis": default_jd,
    "ExtractedResume": default_extract,
    "EditPlan": default_edit_plan,
    "FactCheckResult": default_fact_check,
    "CoverLetter": default_cover_letter,
    "InterviewPrep": default_interview_prep,
    "RecruiterMessage": default_recruiter_message,
}


class FakeLLM:
    def __init__(self, handlers: dict[str, Handler] | None = None):
        self.handlers = {**DEFAULTS, **(handlers or {})}
        self.calls: list[tuple[str, str, list]] = []   # (schema, tier, messages)
        self.tier = "fast"

    def with_structured_output(self, schema, **_):
        return _Bound(self, schema)


class _Bound:
    def __init__(self, llm: FakeLLM, schema):
        self.llm, self.schema = llm, schema

    def with_retry(self, **_):
        return self

    def invoke(self, messages, config=None):
        name = self.schema.__name__
        self.llm.calls.append((name, self.llm.tier, messages))
        out = self.llm.handlers[name](messages)
        return self.schema.model_validate(out) if isinstance(out, dict) else out


def fake_factory(handlers: dict[str, Handler] | None = None):
    """Return (factory, llm). The factory records the tier of each call."""
    llm = FakeLLM(handlers)

    def factory(tier: str, api_key: str):
        llm.tier = tier
        return llm
    return factory, llm
