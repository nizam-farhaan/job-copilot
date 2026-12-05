"""Graph state. Data only: the Gemini key travels in config["configurable"]["api_key"]."""
from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict

from copilot.schemas import (
    CoverLetter,
    JDAnalysis,
    RecruiterMessage,
    ResumeModel,
)


class CopilotState(TypedDict, total=False):
    # inputs
    resume_bytes: bytes
    resume_filename: str
    job_url: str | None
    jd_text: str                       # already set by the UI pre-flight
    recruiter_name: str | None
    tone: Literal["formal", "friendly"]
    # analysis
    jd: JDAnalysis
    resume: ResumeModel
    matched: list[str]
    missing: list[str]
    score_before: float
    score_after: float
    prominence_before: float               # option C (owner, 2026-12-06)
    prominence_after: float
    # tailoring loop
    rewrite_ids: list[str]             # bullets the writer must (re)write
    retry_counts: dict[str, int]
    revision_instruction: str | None
    change_log: list[str]
    # render
    tex: str
    pdf: bytes
    page_count: int
    render_notes: list[str]
    # outputs
    cover_letter: CoverLetter
    cover_pdf: bytes
    interview_prep_md: str
    recruiter_message: RecruiterMessage
    errors: Annotated[list[str], operator.add]  # parallel-safe


class ReviewDecision(TypedDict, total=False):
    action: Literal["approve", "revise"]
    edits: dict[str, str]              # bullet id -> new text (user's words)
    hide: list[str]
    unhide: list[str]
    instruction: str | None            # required when action == "revise"
    add_skills: list[str]              # missing JD skills the user ticked "I have this"
