"""Owner feature (2026-12-06): user ticks missing JD skills they have; the rest get a learning plan."""
import uuid

import pytest
from langgraph.types import Command

from copilot.fake_llm import fake_factory
from copilot.graph import build_graph
from copilot.latex.compile import CompileResult, prescan
from copilot.latex.convert import render_template
from copilot.latex.inject import inject
from copilot.latex.parser import parse_native
from copilot.latex.render import render_resume
from copilot.nodes import interview_prep
from copilot.nodes.human_review import apply_decision
from copilot.schemas import InterviewPrep, JDAnalysis, LearningItem
from copilot.services.checks import check_bullet
from copilot.services.scoring import display_skill, gap_options
from tests.conftest import SAMPLES, needs_tex

JD = JDAnalysis(role="Backend", must_have=["python", "kubernetes", "power bi or tableau"],
                nice_to_have=["grpc", "postgresql"])
MISSING = ["kubernetes", "power bi or tableau", "grpc"]


def test_display_and_options():
    assert display_skill("postgresql") == "PostgreSQL" and display_skill("grpc") == "gRPC"
    assert display_skill("rest api design") == "REST API design"
    assert display_skill("amazon web services") == "AWS" and display_skill("helm") == "Helm"
    assert gap_options(MISSING) == ["kubernetes", "power bi", "tableau", "grpc"]


def test_user_ticked_skills_are_added_only_from_missing(jake_tex):
    m = parse_native(jake_tex)
    new, touched = apply_decision(m, {"add_skills": ["kubernetes", "tableau", "rust", "Python"]},
                                  allowed_skills=gap_options(MISSING))
    assert touched
    line = new.skills[-1]
    assert line.added_by_user and line.category == "Additional"
    assert line.items == ["Kubernetes", "Tableau"]          # rust not offered, python already there
    assert len(new.skills) == len(m.skills) + 1
    again, touched2 = apply_decision(new, {"add_skills": ["kubernetes"]},
                                     allowed_skills=gap_options(MISSING))
    assert not touched2 and again.skills[-1].items == ["Kubernetes", "Tableau"]


def test_native_inject_adds_line_after_last_skills_line(jake_tex):
    m, _ = apply_decision(parse_native(jake_tex), {"add_skills": ["kubernetes", "grpc"]},
                          allowed_skills=gap_options(MISSING))
    tex = inject(m).tex
    assert ("\\textbf{Libraries}{: pandas, NumPy, Matplotlib} \\\\\n"
            "     \\textbf{Additional}{: Kubernetes, gRPC}") in tex
    assert prescan(tex) is None
    back = parse_native(tex)
    assert back.skills[-1].category == "Additional" and back.skills[-1].items == ["Kubernetes", "gRPC"]
    assert [b.text for b in back.all_bullets()] == [b.text for b in m.all_bullets()]


def test_template_renders_added_line():
    from copilot.latex.convert import model_from_extracted
    from copilot.schemas import ExtractedEntry, ExtractedResume, ExtractedSkill
    ext = ExtractedResume(name="A", entries=[ExtractedEntry(kind="experience", section="Experience",
                                                            title="Dev", bullets=["Did X"])],
                          skills=[ExtractedSkill(category="Tools", items=["Excel"])])
    m, _ = apply_decision(model_from_extracted(ext), {"add_skills": ["tableau"]},
                          allowed_skills=gap_options(MISSING))
    tex = render_template(m).tex
    assert "\\textbf{Tools}{: Excel} \\\\" in tex and "\\textbf{Additional}{: Tableau}" in tex


def test_writer_still_cannot_use_user_added_skill_in_a_bullet():
    assert check_bullet("Deployed services", "Deployed services on Kubernetes", JD)


@needs_tex
def test_added_line_compiles_on_one_page(jake_tex):
    m, _ = apply_decision(parse_native(jake_tex), {"add_skills": ["kubernetes", "grpc", "tableau"]},
                          allowed_skills=gap_options(MISSING))
    res = render_resume(m)
    assert res.ok and res.page_count == 1


# ------------------------------------------------------------------ learning plan
def _item(skill):
    return LearningItem(skill=skill, why_it_matters="w", study=["a", "b", "c", "d"],
                        practice_task="p", how_to_talk_about_it="I'm learning it.")


def test_learning_plan_only_for_gaps_must_first_and_capped(jake_tex):
    prep = InterviewPrep(learning_plan=[_item(s) for s in
                                        ["grpc", "kubernetes", "python", "tableau", "made up"]])
    factory, llm = fake_factory({"InterviewPrep": lambda msgs: prep})
    state = {"resume": parse_native(jake_tex), "jd": JD, "missing": ["grpc", "kubernetes",
                                                                       "power bi or tableau"]}
    md = interview_prep.run(state, {"configurable": {"llm_factory": factory}})["interview_prep_md"]
    plan = md.split("## Learning plan")[1]
    order = [plan.index(x) for x in ("### Kubernetes", "### Tableau", "### gRPC")]
    assert order == sorted(order)                      # must-haves first
    assert "### Python" not in plan and "Made Up" not in plan
    assert "- **Study:** a; b; c\n" in plan            # at most 3 topics
    human = llm.calls[0][2][1][1]
    assert '"importance": "must have"' in human and human.index("kubernetes") < human.index("grpc")


def test_no_plan_section_when_no_gaps(jake_tex):
    factory, _ = fake_factory()
    md = interview_prep.run({"resume": parse_native(jake_tex), "jd": JD, "missing": []},
                            {"configurable": {"llm_factory": factory}})["interview_prep_md"]
    assert "Learning plan" not in md


# ------------------------------------------------------------------ through the graph
def test_approve_with_added_skills_updates_score_missing_and_plan():
    d = SAMPLES / "case1"
    inputs = {"resume_bytes": (d / "resume.tex").read_bytes(), "resume_filename": "resume.tex",
              "jd_text": (d / "jd.txt").read_text(encoding="utf-8"), "tone": "formal"}
    graph = build_graph()
    factory, _ = fake_factory()
    cfg = {"configurable": {"thread_id": str(uuid.uuid4()), "llm_factory": factory,
                            "compiler": lambda t: CompileResult(ok=True, pdf=b"%PDF", page_count=1)}}
    for chunk in graph.stream(inputs, cfg, stream_mode="updates"):
        if "__interrupt__" in chunk:
            break
    before = graph.get_state(cfg).values
    assert "kubernetes" in before["missing"]
    graph.invoke(Command(resume={"action": "approve", "edits": {}, "hide": [], "unhide": [],
                                 "instruction": None, "add_skills": ["kubernetes"]}), cfg)
    v = graph.get_state(cfg).values
    assert "kubernetes" not in v["missing"] and "kubernetes" in v["matched"]
    assert v["score_after"] > v["score_before"]
    assert "\\textbf{Additional}{: Kubernetes}" in v["tex"]
    assert "### Kubernetes" not in v["interview_prep_md"]          # added -> no plan for it
    for gap in v["missing"]:
        assert f"### {display_skill(gap)}" in v["interview_prep_md"] or len(v["missing"]) > 5


@pytest.mark.parametrize("bad", ["\\write18{x}", "}{evil}"])
def test_added_skill_text_is_escaped(jake_tex, bad):
    m = parse_native(jake_tex)
    new, _ = apply_decision(m, {"add_skills": [bad]}, allowed_skills=None)
    tex = inject(new).tex
    assert prescan(tex) is None
