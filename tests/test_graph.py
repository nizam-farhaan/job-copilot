"""Graph tests with a fake LLM and a fake compiler (LLD 'test_graph.py'):
parallel join, fact-check loop retries only failed ids and reverts after 2,
interrupt then approve reaches all three outputs, revise keeps user edits."""
import uuid

import pytest
from langgraph.types import Command

from copilot.fake_llm import fake_factory, tag_json
from copilot.graph import build_graph
from copilot.latex.compile import CompileResult
from copilot.schemas import BulletEdit, EditPlan, FactCheckResult, FactVerdict
from tests.conftest import SAMPLES

OUTPUTS = {"cover_letter", "interview_prep", "recruiter_message"}


def fake_compiler(tex: str) -> CompileResult:
    return CompileResult(ok=True, pdf=b"%PDF-1.4 fake", page_count=1)


def cfg(handlers=None):
    factory, llm = fake_factory(handlers)
    return {"configurable": {"thread_id": str(uuid.uuid4()), "llm_factory": factory,
                             "api_key": "k", "compiler": fake_compiler}}, llm


def inputs(n: int = 1) -> dict:
    d = SAMPLES / f"case{n}"
    resume = next(p for p in (d / "resume.tex", d / "resume.pdf", d / "resume.txt") if p.exists())
    return {"resume_bytes": resume.read_bytes(), "resume_filename": resume.name,
            "jd_text": (d / "jd.txt").read_text(encoding="utf-8"), "tone": "friendly",
            "recruiter_name": "Ana", "job_url": None}


def run_until_pause(graph, payload, config) -> tuple[list[str], bool]:
    nodes, paused = [], False
    for chunk in graph.stream(payload, config, stream_mode="updates"):
        if "__interrupt__" in chunk:
            paused = True
            break
        nodes.extend(chunk)
    return nodes, paused


def decision(action="approve", edits=None, hide=None, unhide=None, instruction=None):
    return Command(resume={"action": action, "edits": edits or {}, "hide": hide or [],
                           "unhide": unhide or [], "instruction": instruction})


# ------------------------------------------------------------------ parallel join
def test_parallel_join_then_pause_at_review():
    graph = build_graph()
    config, _ = cfg()
    nodes, paused = run_until_pause(graph, inputs(1), config)
    assert paused
    assert set(nodes[:2]) == {"fetch_jd", "parse_resume"}
    assert nodes.index("gap_finder") > max(nodes.index("analyze_jd"), nodes.index("parse_resume"))
    assert nodes[-1] == "render"
    snap = graph.get_state(config)
    assert snap.next == ("human_review",)
    assert snap.tasks[0].interrupts[0].value == {"stage": "review"}


# ------------------------------------------------------------------ fact-check loop
def test_fact_check_loop_retries_only_failed_ids_and_reverts_after_two():
    """exp1_b1 always fails the LLM check; exp1_b2 fails once then passes; others pass."""
    writer_requests: list[list[str]] = []
    attempts = {"exp1_b2": 0}

    def writer(messages):
        bullets = tag_json(messages, "bullets_to_rewrite")
        writer_requests.append([b["id"] for b in bullets])
        return EditPlan(bullet_edits=[
            BulletEdit(id=b["id"], relevance=0.7,
                       new_text="Recently " + b["original_text"][0].lower() + b["original_text"][1:])
            for b in bullets])

    def checker(messages):
        out = []
        for p in tag_json(messages, "pairs"):
            ok = True
            if p["id"] == "exp1_b1":
                ok = False
            if p["id"] == "exp1_b2":
                attempts["exp1_b2"] += 1
                ok = attempts["exp1_b2"] > 1
            out.append(FactVerdict(id=p["id"], passed=ok, issue=None if ok else "unsupported"))
        return FactCheckResult(verdicts=out)

    graph = build_graph()
    config, _ = cfg({"EditPlan": writer, "FactCheckResult": checker})
    nodes, paused = run_until_pause(graph, inputs(1), config)
    assert paused
    assert nodes.count("tailor_writer") == 3 and nodes.count("fact_checker") == 3
    assert len(writer_requests[0]) == 20
    assert writer_requests[1] == ["exp1_b1", "exp1_b2"]     # only the failed ones
    assert writer_requests[2] == ["exp1_b1"]
    values = graph.get_state(config).values
    r = values["resume"]
    assert r.bullet("exp1_b1").fact_status == "reverted"
    assert r.bullet("exp1_b1").text == r.bullet("exp1_b1").original_text
    assert r.bullet("exp1_b2").fact_status == "passed" and r.bullet("exp1_b2").changed
    assert r.bullet("exp2_b1").fact_status == "passed"
    assert values["retry_counts"] == {"exp1_b1": 2, "exp1_b2": 1}
    assert values["pdf"] == b"%PDF-1.4 fake" and values["page_count"] == 1
    assert r"\resumeItem{Recently developed a game in Java" in values["tex"]


# ------------------------------------------------------------------ approve
@pytest.mark.parametrize("n", [1, 2, 3])
def test_interrupt_then_approve_reaches_all_three_outputs(n):
    graph = build_graph()
    config, llm = cfg()
    run_until_pause(graph, inputs(n), config)
    nodes, paused = run_until_pause(graph, decision("approve"), config)
    assert not paused
    assert nodes[0] == "human_review" and set(nodes[1:]) == OUTPUTS
    v = graph.get_state(config).values
    assert v["cover_letter"].paragraphs and v["cover_pdf"] == b"%PDF-1.4 fake"
    assert v["interview_prep_md"].startswith("# Interview prep")
    assert v["recruiter_message"].body
    assert "score_after" in v and 0 <= v["score_after"] <= 100
    assert 0 <= v["prominence_before"] <= 100 and 0 <= v["prominence_after"] <= 100
    assert graph.get_state(config).next == ()
    tiers = {name: tier for name, tier, _ in llm.calls}
    assert tiers["CoverLetter"] == "strong" and tiers["InterviewPrep"] == "strong"
    assert tiers["RecruiterMessage"] == "fast"


def test_approve_with_edits_rerenders_with_user_text():
    graph = build_graph()
    config, _ = cfg()
    run_until_pause(graph, inputs(1), config)
    run_until_pause(graph, decision("approve", edits={"exp2_b1": "Set up 200 campus computers & labs"},
                                    hide=["exp3_b6"]), config)
    v = graph.get_state(config).values
    b = v["resume"].bullet("exp2_b1")
    assert b.edited_by_user and b.fact_status == "passed" and b.changed
    assert r"\resumeItem{Set up 200 campus computers \& labs}" in v["tex"]
    assert r"% \resumeItem{Presented virtually" in v["tex"]
    assert v["resume"].bullet("exp3_b6").hidden


# ------------------------------------------------------------------ revise
def test_revise_keeps_user_edits_and_loops_through_writer():
    seen = []

    def writer(messages):
        bullets = tag_json(messages, "bullets_to_rewrite")
        instr = messages[1][1].split("<revision_instruction>")[1].split("</revision_instruction>")[0]
        seen.append(([b["id"] for b in bullets], instr))
        # tries to overwrite everything it was given, and also the user's bullet
        ids = [b["id"] for b in bullets] + ["exp2_b1"]
        return EditPlan(bullet_edits=[BulletEdit(id=i, new_text=f"Rewritten {i}", relevance=0.5)
                                      for i in ids])

    graph = build_graph()
    config, _ = cfg({"EditPlan": writer})
    run_until_pause(graph, inputs(1), config)
    user_text = "Configured campus computers with managers"
    nodes, paused = run_until_pause(
        graph, decision("revise", edits={"exp2_b1": user_text}, instruction="Focus on APIs"), config)
    assert paused
    assert nodes == ["human_review", "tailor_writer", "fact_checker", "render"]
    ids, instr = seen[1]
    assert "exp2_b1" not in ids and len(ids) == 19
    assert instr == "Focus on APIs"
    v = graph.get_state(config).values
    b = v["resume"].bullet("exp2_b1")
    assert b.text == user_text and b.edited_by_user and b.fact_status == "passed"
    assert v["resume"].bullet("exp1_b1").text == "Rewritten exp1_b1"
    assert v["retry_counts"] == {}
    # then approve: outputs produced, user's words still there
    run_until_pause(graph, decision("approve"), config)
    v = graph.get_state(config).values
    assert v["resume"].bullet("exp2_b1").text == user_text
    assert v["revision_instruction"] is None
    assert v["cover_letter"] and v["recruiter_message"] and v["interview_prep_md"]


def test_revise_resets_retry_counts():
    attempts = {"n": 0}

    def checker(messages):
        attempts["n"] += 1
        return FactCheckResult(verdicts=[FactVerdict(id=p["id"], passed=attempts["n"] > 1,
                                                     issue="x") for p in tag_json(messages, "pairs")])
    graph = build_graph()
    config, _ = cfg({"FactCheckResult": checker})
    run_until_pause(graph, inputs(1), config)
    assert graph.get_state(config).values["retry_counts"]          # first pass retried
    run_until_pause(graph, decision("revise", instruction="shorter"), config)
    assert graph.get_state(config).values["retry_counts"] == {}


def test_revise_without_instruction_uses_default():
    graph = build_graph()
    config, _ = cfg()
    run_until_pause(graph, inputs(1), config)
    run_until_pause(graph, decision("revise", instruction="  "), config)
    assert graph.get_state(config).values["revision_instruction"]


def test_cover_letter_can_be_revised_outside_the_graph():
    from copilot.nodes import cover_letter

    graph = build_graph()
    config, llm = cfg()
    run_until_pause(graph, inputs(1), config)
    run_until_pause(graph, decision("approve"), config)
    values = graph.get_state(config).values
    n_calls = len(llm.calls)
    out = cover_letter.run(values, config, instruction="Mention education technology")
    graph.update_state(config, out, as_node="cover_letter")
    assert len(llm.calls) == n_calls + 1 and llm.calls[-1][0] == "CoverLetter"
    msgs = llm.calls[-1][2]
    assert "Mention education technology" in msgs[1][1] and "<previous_letter>" in msgs[1][1]
    assert graph.get_state(config).values["cover_pdf"] == b"%PDF-1.4 fake"
