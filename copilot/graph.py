"""LangGraph wiring. See docs/LLD.md 'Graph state and wiring'."""
from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

from copilot import schemas
from copilot.nodes import analyze_jd, fetch_jd, gap_finder, parse_resume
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

    g.add_edge(START, "fetch_jd")
    g.add_edge(START, "parse_resume")
    g.add_edge("fetch_jd", "analyze_jd")
    g.add_edge(["analyze_jd", "parse_resume"], "gap_finder")   # waits for both
    g.add_edge("gap_finder", END)
    return g.compile(checkpointer=checkpointer if checkpointer is not None else make_checkpointer())
