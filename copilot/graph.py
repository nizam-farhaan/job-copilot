"""LangGraph wiring. See docs/LLD.md 'Graph state and wiring'."""
from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

from copilot import schemas
from copilot.nodes import (
    analyze_jd,
    cover_letter,
    fact_checker,
    fetch_jd,
    gap_finder,
    human_review,
    interview_prep,
    parse_resume,
    recruiter_message,
    render,
    tailor_writer,
)
from copilot.state import CopilotState

# Our Pydantic types are stored in the checkpoint; allow exactly these, nothing else.
_ALLOWED = [("copilot.schemas", name) for name in dir(schemas)
            if isinstance(getattr(schemas, name), type)
            and issubclass(getattr(schemas, name), schemas.BaseModel)
            and getattr(schemas, name).__module__ == "copilot.schemas"]


def make_checkpointer() -> MemorySaver:
    return MemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=_ALLOWED))


def build_graph(checkpointer=None):
    g = StateGraph(CopilotState)
    g.add_node("fetch_jd", fetch_jd.run)
    g.add_node("parse_resume", parse_resume.run)
    g.add_node("analyze_jd", analyze_jd.run)
    g.add_node("gap_finder", gap_finder.run)
    g.add_node("tailor_writer", tailor_writer.run)
    g.add_node("fact_checker", fact_checker.run)
    g.add_node("render", render.run)
    g.add_node("human_review", human_review.run)
    g.add_node("cover_letter", cover_letter.run)
    g.add_node("interview_prep", interview_prep.run)
    g.add_node("recruiter_message", recruiter_message.run)

    g.add_edge(START, "fetch_jd")
    g.add_edge(START, "parse_resume")
    g.add_edge("fetch_jd", "analyze_jd")
    g.add_edge(["analyze_jd", "parse_resume"], "gap_finder")   # waits for both
    g.add_edge("gap_finder", "tailor_writer")
    g.add_edge("tailor_writer", "fact_checker")
    g.add_conditional_edges("fact_checker", fact_checker.after_check,
                            ["tailor_writer", "render"])
    g.add_edge("render", "human_review")
    g.add_conditional_edges("human_review", human_review.after_review,
                            ["tailor_writer", *human_review.OUTPUT_NODES])
    for n in human_review.OUTPUT_NODES:                         # parallel fan-out
        g.add_edge(n, END)
    return g.compile(checkpointer=checkpointer if checkpointer is not None else make_checkpointer())
