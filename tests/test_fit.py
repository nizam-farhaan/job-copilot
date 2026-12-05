"""Fit and recover loop. A fake compiler makes page count depend on visible bullets,
so the logic is tested without pdflatex; one real test runs when pdflatex exists."""
import pytest

from copilot.latex.compile import CompileResult
from copilot.latex.parser import parse_native
from copilot.latex.render import pick_bullet_to_hide, render_resume
from copilot.schemas import ResumeModel
from tests.conftest import needs_tex


def fake_compiler(limit: int):
    """1 page while at most `limit` visible \\resumeItem lines, else 2."""
    def compiler(tex: str) -> CompileResult:
        visible = sum(1 for ln in tex.split("\n")
                      if "\\resumeItem{" in ln and not ln.lstrip().startswith("%")
                      and "newcommand" not in ln and "#1" not in ln)
        pages = 1 if visible <= limit else 2
        return CompileResult(ok=True, pdf=b"%PDF-fake", page_count=pages)
    return compiler


@pytest.fixture
def model(jake_tex) -> ResumeModel:
    m = parse_native(jake_tex)
    for b in m.all_bullets():
        b.relevance = 0.8
    return m


def test_overlong_ends_at_one_page_hiding_lowest_relevance(model):
    total = len(model.all_bullets())       # 20
    model.bullet("exp2_b1").relevance = 0.1
    model.bullet("proj2_b1").relevance = 0.2
    model.bullet("exp3_b5").relevance = 0.3
    res = render_resume(model, compiler=fake_compiler(total - 3))
    assert res.page_count == 1
    hidden = {b.id for b in res.model.all_bullets() if b.hidden}
    assert hidden == {"exp2_b1", "proj2_b1", "exp3_b5"}
    assert len(res.notes) == 3


def test_never_hides_user_edited(model):
    model.bullet("exp2_b1").relevance = 0.0
    model.bullet("exp2_b1").edited_by_user = True
    model.bullet("exp2_b2").relevance = 0.1
    res = render_resume(model, compiler=fake_compiler(len(model.all_bullets()) - 1))
    assert not res.model.bullet("exp2_b1").hidden
    assert res.model.bullet("exp2_b2").hidden


def test_never_hides_last_visible_bullet_of_entry(model):
    e = model.entry("exp1")
    for b in e.bullets:
        b.relevance = 0.0
    e.bullets[0].hidden = True
    e.bullets[1].hidden = True
    pick = pick_bullet_to_hide(model)
    assert pick is not None and pick.id != "exp1_b3"


def test_ties_hide_last_in_entry(model):
    pick = pick_bullet_to_hide(model)
    # all relevance 0.8 -> the last bullet of whichever entry; entries tie on index too,
    # so the deepest index wins: exp3 has 6 bullets
    assert pick.id == "exp3_b6"


def test_max_three_passes_then_note(model):
    res = render_resume(model, compiler=fake_compiler(5))
    assert sum(b.hidden for b in res.model.all_bullets()) == 3
    assert res.page_count == 2
    assert "Still 2 pages" in res.notes[-1]


def test_input_model_not_mutated(model):
    render_resume(model, compiler=fake_compiler(1))
    assert not any(b.hidden for b in model.all_bullets())


def test_compile_error_reverts_offending_bullet(model):
    model.bullet("exp1_b2").text = "Bad bullet"
    model.bullet("exp1_b1").text = "Good rewrite"
    calls = []

    def compiler(tex):
        calls.append(tex)
        lines = tex.split("\n")
        for n, ln in enumerate(lines, start=1):
            if "Bad bullet" in ln:
                return CompileResult(ok=False, log=f"l.{n} boom", error_line=n,
                                     reason="compile error")
        return CompileResult(ok=True, pdf=b"%PDF", page_count=1)

    res = render_resume(model, compiler=compiler)
    assert res.ok
    b = res.model.bullet("exp1_b2")
    assert b.fact_status == "reverted" and b.text == b.original_text
    assert res.model.bullet("exp1_b1").text == "Good rewrite"
    assert len(calls) == 2


def test_refused_returns_no_pdf(model):
    res = render_resume(model, compiler=lambda t: CompileResult(ok=False, refused=True,
                                                               reason="refused: x"))
    assert not res.ok and "refused" in res.notes[0]


@needs_tex
def test_real_overlong_resume_fits_one_page(jake_tex):
    m = parse_native(jake_tex)
    filler = ("Developed and maintained a full-stack web application using Flask, React and "
              "PostgreSQL to analyze collaboration data for students")
    for b in m.all_bullets():
        b.relevance = 0.9
    # pad: make several bullets long two-liners with low relevance
    for bid in ["exp3_b4", "exp3_b5", "exp3_b6", "proj2_b3", "proj2_b4", "proj1_b4"]:
        b = m.bullet(bid)
        b.text = filler + " " + filler
        b.relevance = 0.1
    m.bullet("exp3_b6").edited_by_user = True
    res = render_resume(m)
    assert res.ok
    assert res.page_count == 1, res.notes
    assert not res.model.bullet("exp3_b6").hidden
