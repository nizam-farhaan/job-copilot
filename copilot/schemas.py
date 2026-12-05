"""All Pydantic models. `ResumeModel` is the single source of truth for a resume."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FactStatus = Literal["unchecked", "passed", "failed", "reverted"]


class Bullet(BaseModel):
    id: str                      # "exp1_b3", stable for the session
    original_raw: str            # LaTeX arg exactly as in the source
    original_text: str           # plain text of original_raw
    text: str                    # current plain text (= original_text until edited)
    changed: bool = False        # writer changed it
    hidden: bool = False         # commented out with %
    edited_by_user: bool = False # frozen for the writer
    fact_status: FactStatus = "unchecked"
    fact_issue: str | None = None
    relevance: float = 0.5       # writer's 0-1 score, used to trim to 1 page
    span: tuple[int, int] | None = None        # offsets of the arg content (native mode)
    macro_span: tuple[int, int] | None = None  # offsets of the whole \resumeItem{...}


class Entry(BaseModel):          # a job, project or school
    id: str                      # "exp1"
    kind: Literal["education", "experience", "project"]
    section: str                 # section name as written, e.g. "Experience"
    heading: dict[str, str]      # locked, plain text
    heading_raw: list[str] = Field(default_factory=list)
    tech: list[str] = Field(default_factory=list)
    tech_raw: list[str] = Field(default_factory=list)
    tech_span: tuple[int, int] | None = None
    bullets: list[Bullet] = Field(default_factory=list)  # list order = display order


class SkillLine(BaseModel):
    category: str                # "Languages" (locked)
    items: list[str]             # plain, reorder only
    items_raw: list[str] = Field(default_factory=list)
    span: tuple[int, int] | None = None
    added_by_user: bool = False  # line created from skills the user ticked on Review (owner, 2026-12-06)


class ResumeModel(BaseModel):
    mode: Literal["native", "template"]
    source_tex: str | None = None
    header: dict[str, str] = Field(default_factory=dict)
    header_raw: str | None = None
    entries: list[Entry] = Field(default_factory=list)
    skills: list[SkillLine] = Field(default_factory=list)

    # ---- helpers -------------------------------------------------------
    def all_bullets(self) -> list[Bullet]:
        return [b for e in self.entries for b in e.bullets]

    def bullet(self, bullet_id: str) -> Bullet:
        for b in self.all_bullets():
            if b.id == bullet_id:
                return b
        raise KeyError(bullet_id)

    def entry(self, entry_id: str) -> Entry:
        for e in self.entries:
            if e.id == entry_id:
                return e
        raise KeyError(entry_id)

    def entry_of(self, bullet_id: str) -> Entry:
        for e in self.entries:
            if any(b.id == bullet_id for b in e.bullets):
                return e
        raise KeyError(bullet_id)

    def visible_bullets(self) -> list[Bullet]:
        return [b for b in self.all_bullets() if not b.hidden]

    def _text(self, bullets_of) -> str:
        parts: list[str] = []
        for e in self.entries:
            parts.extend(v for v in e.heading.values() if v)
            parts.extend(e.tech)
            parts.extend(bullets_of(e))
        for s in self.skills:
            parts.append(s.category)
            parts.extend(s.items)
        return "\n".join(parts)

    def visible_text(self) -> str:
        """Headings, tech, visible bullets (current text) and skills, plain text."""
        return self._text(lambda e: [b.text for b in e.bullets if not b.hidden])

    def full_original_text(self) -> str:
        """Everything the resume originally said, hidden or not."""
        return self._text(lambda e: [b.original_text for b in e.bullets])


class JDAnalysis(BaseModel):
    role: str
    company: str | None = None
    seniority: str | None = None
    must_have: list[str] = Field(default_factory=list)
    nice_to_have: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)


class BulletEdit(BaseModel):
    id: str
    new_text: str | None = None
    hide: bool = False
    relevance: float = Field(0.5, ge=0, le=1)


class OrderItem(BaseModel):       # Gemini structured output handles lists better than dicts
    key: str
    order: list[str]


class EditPlan(BaseModel):
    bullet_edits: list[BulletEdit] = Field(default_factory=list)
    entry_order: list[OrderItem] = Field(default_factory=list)
    skills_order: list[OrderItem] = Field(default_factory=list)
    project_tech_order: list[OrderItem] = Field(default_factory=list)
    change_log: list[str] = Field(default_factory=list)


class FactVerdict(BaseModel):
    id: str
    passed: bool
    issue: str | None = None


class FactCheckResult(BaseModel):
    verdicts: list[FactVerdict] = Field(default_factory=list)


class Story(BaseModel):
    bullet_id: str
    prompt: str
    star_outline: str


class LearningItem(BaseModel):          # owner, 2026-12-06: plan for skills the resume lacks
    skill: str
    why_it_matters: str                 # what the job uses it for
    study: list[str] = Field(default_factory=list)   # 2-3 concrete topics to learn
    practice_task: str                  # a small hands-on task to prove it
    how_to_talk_about_it: str           # an honest line for the interview


class InterviewPrep(BaseModel):
    must_know_topics: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    stories: list[Story] = Field(default_factory=list)
    gaps_to_brush_up: list[str] = Field(default_factory=list)
    questions_to_ask: list[str] = Field(default_factory=list)
    learning_plan: list[LearningItem] = Field(default_factory=list)


class CoverLetter(BaseModel):
    greeting: str
    paragraphs: list[str]        # 3-4 paragraphs, ~250 words


class RecruiterMessage(BaseModel):
    subject: str
    body: str                    # ~120 words


# ---- template mode: what the LLM returns when structuring a PDF/TXT resume ----
class ExtractedEntry(BaseModel):
    kind: Literal["education", "experience", "project"]
    section: str
    title: str
    organization: str = ""
    location: str = ""
    dates: str = ""
    tech: list[str] = Field(default_factory=list)
    bullets: list[str] = Field(default_factory=list)


class ExtractedSkill(BaseModel):
    category: str
    items: list[str]


class ExtractedResume(BaseModel):
    name: str
    phone: str = ""
    email: str = ""
    links: list[str] = Field(default_factory=list)
    entries: list[ExtractedEntry] = Field(default_factory=list)
    skills: list[ExtractedSkill] = Field(default_factory=list)
