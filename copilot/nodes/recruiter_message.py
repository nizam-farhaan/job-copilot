"""recruiter_message: fast model -> RecruiterMessage, <= 120 words, chosen tone."""
from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from copilot.llm import call_structured, data_block
from copilot.nodes.outputs_common import bullets_json, trim_words
from copilot.schemas import RecruiterMessage

MAX_WORDS = 120


def run(state: dict, config: RunnableConfig = None) -> dict:  # type: ignore[assignment]
    jd = state["jd"]
    tone = state.get("tone") or "formal"
    msg = call_structured(
        config, "fast", RecruiterMessage, "recruiter_message",
        tone=tone if tone in ("formal", "friendly") else "formal",
        recruiter_name=state.get("recruiter_name") or "",
        job_analysis=data_block("job_analysis", jd.model_dump_json(indent=1)),
        resume_highlights=bullets_json(state["resume"], tag="resume_highlights"),
    )
    body = trim_words(msg.body, MAX_WORDS)
    subject = " ".join(msg.subject.split()[:12]) or f"{jd.role} role"
    return {"recruiter_message": RecruiterMessage(subject=subject, body=body)}
