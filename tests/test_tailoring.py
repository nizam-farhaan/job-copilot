"""Phase 5: writer plan validation, fact checker retries/reverts, graph up to render."""
import json
import uuid

import pytest

from copilot.fake_llm import fake_factory, tag_json
from copilot.graph import build_graph
from copilot.latex.compile import CompileResult
from copilot.latex.parser import parse_native
from copilot.nodes import fact_checker, tailor_writer
from copilot.nodes.tailor_writer import apply_plan, strip_latex
from copilot.schemas import (
    BulletEdit,
    EditPlan,
    FactCheckResult,
    FactVerdict,
    JDAnalysis,
    OrderItem,
)
from tests.conftest import SAMPLES

JD = JDAnalysis(role="Backend Engineer", must_have=["python", "postgresql", "kafka"],
                nice_to_have=["celery"])


@pytest.fixture
def resume(jake_tex):
    return parse_native(jake_tex)


def fake_compiler(tex: str) -> CompileResult:
    return CompileResult(ok=True, pdf=b"%PDF-1.4 fake", page_count=1)


def cfg(handlers=None):
    factory, llm = fake_factory(handlers)
    return {"configurable": {"thread_id": str(uuid.uuid4()), "llm_factory": factory,
                             "api_key": "k", "compiler": fake_compiler}}, llm


# ------------------------------------------------------------------ plan validation
def test_strip_latex():
    assert strip_latex(r"Built \textbf{fast} APIs with C\# \& Go {x}") == "Built fast APIs with C# & Go x"


def test_rule1_drops_ids_not_in_rewrite_and_user_edited(resume):
    resume.bullet("exp1_b2").edited_by_user = True
    resume.bullet("exp1_b2").text = "My own words"
    plan = EditPlan(bullet_edits=[
        BulletEdit(id="exp1_b1", new_text="Built a REST API with FastAPI", relevance=0.9),
        BulletEdit(id="exp1_b2", new_text="Writer overwrite", relevance=0.9),
        BulletEdit(id="exp2_b1", new_text="Not allowed", relevance=0.1),
        BulletEdit(id="nope_b9", new_text="Unknown", relevance=0.1),
    ])
    m, _ = apply_plan(resume, plan, ["exp1_b1", "exp1_b2"])
    assert m.bullet("exp1_b1").text == "Built a REST API with FastAPI"
    assert m.bullet("exp1_b1").changed and m.bullet("exp1_b1").fact_status == "unchecked"
    assert m.bullet("exp1_b2").text == "My own words"
    assert m.bullet("exp2_b1").text == resume.bullet("exp2_b1").text


def test_rule2_orders_must_be_exact_permutations(resume):
    plan = EditPlan(
        entry_order=[OrderItem(key="exp1", order=["exp1_b3", "exp1_b1", "exp1_b2"]),
                     OrderItem(key="exp2", order=["exp2_b1", "exp2_b2"]),            # missing one
                     OrderItem(key="exp3", order=["exp3_b1", "exp1_b1", "exp3_b3",    # foreign id
                                                  "exp3_b4", "exp3_b5", "exp3_b6"])],
        skills_order=[OrderItem(key="Libraries", order=["Matplotlib", "pandas", "NumPy"]),
                      OrderItem(key="Languages", order=["Python", "Rust"])],
        project_tech_order=[OrderItem(key="proj1", order=["Docker", "PostgreSQL", "React",
                                                          "Flask", "Python"])])
    m, _ = apply_plan(resume, plan, [b.id for b in resume.all_bullets()])
    assert [b.id for b in m.entry("exp1").bullets] == ["exp1_b3", "exp1_b1", "exp1_b2"]
    assert [b.id for b in m.entry("exp2").bullets] == ["exp2_b1", "exp2_b2", "exp2_b3"]
    assert [b.id for b in m.entry("exp3").bullets][1] == "exp3_b2"
    lib = next(s for s in m.skills if s.category == "Libraries")
    assert lib.items == ["Matplotlib", "pandas", "NumPy"] and lib.items_raw == lib.items
    assert m.skills[0].items == resume.skills[0].items
    assert m.entry("proj1").tech == ["Docker", "PostgreSQL", "React", "Flask", "Python"]


def test_rule3_never_hides_every_bullet(resume):
    plan = EditPlan(bullet_edits=[BulletEdit(id=f"exp1_b{i}", hide=True, relevance=0.1)
                                  for i in (1, 2, 3)])
    m, notes = apply_plan(resume, plan, ["exp1_b1", "exp1_b2", "exp1_b3"])
    assert sum(not b.hidden for b in m.entry("exp1").bullets) == 1
    assert len(notes) == 2


def test_rule4_and_rule5(resume):
    original = resume.bullet("exp2_b1").text
    plan = EditPlan(bullet_edits=[
        BulletEdit(id="exp2_b1", new_text=original, relevance=0.4),
        BulletEdit(id="exp2_b2", new_text=r"\textbf{Diagnosed} computer problems for students",
                   relevance=0.6)])
    m, _ = apply_plan(resume, plan, ["exp2_b1", "exp2_b2"])
    assert not m.bullet("exp2_b1").changed and m.bullet("exp2_b1").relevance == 0.4
    assert m.bullet("exp2_b2").text == "Diagnosed computer problems for students"


def test_order_by_relevance_when_no_entry_order(resume):
    ids = [b.id for b in resume.all_bullets()]
    rel = {"proj1_b4": 0.9, "proj1_b1": 0.7, "exp1_b3": 0.9}
    plan = EditPlan(bullet_edits=[BulletEdit(id=i, relevance=rel.get(i, 0.5)) for i in ids],
                    entry_order=[OrderItem(key="exp1", order=["exp1_b1", "exp1_b2", "exp1_b3"])])
    m, notes = apply_plan(resume, plan, ids, order_by_relevance=True)
    assert [b.id for b in m.entry("proj1").bullets] == ["proj1_b4", "proj1_b1", "proj1_b2",
                                                       "proj1_b3"]
    assert [b.id for b in m.entry("exp1").bullets] == ["exp1_b1", "exp1_b2", "exp1_b3"]  # explicit order wins
    assert [b.id for b in m.entry("exp2").bullets] == ["exp2_b1", "exp2_b2", "exp2_b3"]  # ties keep order
    m2, _ = apply_plan(resume, plan, ids, order_by_relevance=False)
    assert [b.id for b in m2.entry("proj1").bullets][0] == "proj1_b1"


def test_order_by_relevance_skips_entries_with_user_edits(resume):
    resume.bullet("proj1_b2").edited_by_user = True
    ids = [b.id for b in resume.all_bullets() if b.id != "proj1_b2"]
    plan = EditPlan(bullet_edits=[BulletEdit(id="proj1_b4", relevance=0.95)])
    m, _ = apply_plan(resume, plan, ids, order_by_relevance=True)
    assert [b.id for b in m.entry("proj1").bullets][0] == "proj1_b1"


def test_punctuation_only_edits_do_not_count_as_changes(resume):
    b1, b2 = resume.bullet("exp2_b1"), resume.bullet("proj1_b2")   # proj1_b2 has a curly apostrophe
    plan = EditPlan(bullet_edits=[
        BulletEdit(id="exp2_b1", new_text=b1.original_text + ".", relevance=0.3),
        BulletEdit(id="proj1_b2", new_text=b2.original_text.replace("’", "'") + ".",
                   relevance=0.3),
        BulletEdit(id="exp1_b1", new_text="Built a REST API with FastAPI and PostgreSQL.",
                   relevance=0.9)])
    m, _ = apply_plan(resume, plan, ["exp2_b1", "proj1_b2", "exp1_b1"])
    assert not m.bullet("exp2_b1").changed and m.bullet("exp2_b1").text == b1.original_text
    assert not m.bullet("proj1_b2").changed
    assert m.bullet("exp1_b1").text == "Built a REST API with FastAPI and PostgreSQL"   # style kept


def test_writer_sends_only_rewrite_ids_and_plain_text(resume):
    seen = {}

    def handler(messages):
        seen["bullets"] = tag_json(messages, "bullets_to_rewrite")
        seen["system"] = messages[0][1]
        return EditPlan()
    config, llm = cfg({"EditPlan": handler})
    tailor_writer.run({"resume": resume, "jd": JD, "rewrite_ids": ["exp1_b1", "exp3_b1"]}, config)
    assert [b["id"] for b in seen["bullets"]] == ["exp1_b1", "exp3_b1"]
    assert all("original_raw" not in b and "span" not in b for b in seen["bullets"])
    assert "\\emph" not in json.dumps(seen["bullets"])
    assert llm.calls[0][1] == "strong"


def test_writer_skips_llm_when_nothing_to_rewrite(resume):
    config, llm = cfg()
    assert tailor_writer.run({"resume": resume, "jd": JD, "rewrite_ids": []}, config) == {}
    assert llm.calls == []


# ------------------------------------------------------------------ fact checker
def _changed(resume, **texts):
    m = resume.model_copy(deep=True)
    for bid, t in texts.items():
        b = m.bullet(bid)
        b.text, b.changed, b.fact_status = t, True, "unchecked"
    return m


def test_code_checks_run_before_llm(resume):
    m = _changed(resume, exp1_b1="Built a REST API with FastAPI, PostgreSQL and Kafka",
                 exp1_b3="Explored visualising GitHub collaboration in classrooms")
    config, llm = cfg()
    out = fact_checker.run({"resume": m, "jd": JD, "retry_counts": {}}, config)
    assert out["rewrite_ids"] == ["exp1_b1"]
    assert "kafka" in out["resume"].bullet("exp1_b1").fact_issue
    pairs = tag_json(llm.calls[0][2], "pairs")
    assert [p["id"] for p in pairs] == ["exp1_b3"]          # only the code-clean one
    assert out["resume"].bullet("exp1_b3").fact_status == "passed"


def test_llm_failure_goes_back_then_reverts(resume):
    m = _changed(resume, exp2_b1="Led a team to set up campus computers")
    config, _ = cfg({"FactCheckResult": lambda msgs: FactCheckResult(verdicts=[
        FactVerdict(id="exp2_b1", passed=False, issue="adds leadership")])})
    out1 = fact_checker.run({"resume": m, "jd": JD, "retry_counts": {}}, config)
    assert out1["rewrite_ids"] == ["exp2_b1"] and out1["retry_counts"] == {"exp2_b1": 1}
    m2 = _changed(out1["resume"], exp2_b1="Led the campus computer setup")
    out2 = fact_checker.run({"resume": m2, "jd": JD, "retry_counts": out1["retry_counts"]}, config)
    assert out2["retry_counts"] == {"exp2_b1": 2}
    m3 = _changed(out2["resume"], exp2_b1="Headed campus computer setup")
    out3 = fact_checker.run({"resume": m3, "jd": JD, "retry_counts": out2["retry_counts"]}, config)
    b = out3["resume"].bullet("exp2_b1")
    assert out3["rewrite_ids"] == []
    assert b.fact_status == "reverted" and b.text == b.original_text and not b.changed


def test_missing_verdict_counts_as_failure(resume):
    m = _changed(resume, exp2_b2="Assessed and fixed computer problems for students and staff")
    config, _ = cfg({"FactCheckResult": lambda msgs: FactCheckResult(verdicts=[])})
    out = fact_checker.run({"resume": m, "jd": JD, "retry_counts": {}}, config)
    assert out["rewrite_ids"] == ["exp2_b2"]


def test_after_check_routing():
    assert fact_checker.after_check({"rewrite_ids": ["a"]}) == "tailor_writer"
    assert fact_checker.after_check({"rewrite_ids": []}) == "render"


