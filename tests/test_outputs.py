"""Phase 6 output nodes: limits, payloads, and that only approved resume facts are sent."""
import uuid

from copilot.fake_llm import fake_factory
from copilot.latex.compile import CompileResult
from copilot.latex.parser import parse_native
from copilot.nodes import cover_letter, interview_prep, recruiter_message
from copilot.nodes.human_review import apply_decision, after_review, OUTPUT_NODES
from copilot.nodes.outputs_common import trim_words, words
from copilot.schemas import CoverLetter, InterviewPrep, JDAnalysis, RecruiterMessage, Story

JD = JDAnalysis(role="Backend Engineer", company="Acme", must_have=["python"])


def cfg(handlers=None):
    factory, llm = fake_factory(handlers)
    return {"configurable": {"thread_id": str(uuid.uuid4()), "llm_factory": factory,
                             "api_key": "k",
                             "compiler": lambda t: CompileResult(ok=True, pdf=b"%PDF",
                                                                 page_count=1)}}, llm


def state(jake_tex, **kw):
    m = parse_native(jake_tex)
    m.bullet("exp3_b6").hidden = True
    return {"resume": m, "jd": JD, "jd_text": "We need Python.", "missing": ["kafka"],
            "recruiter_name": None, "tone": "formal", **kw}


# ------------------------------------------------------------------ review helpers
def test_apply_decision(jake_tex):
    m = parse_native(jake_tex)
    m.bullet("exp1_b1").hidden = True
    new, touched = apply_decision(m, {"edits": {"exp2_b1": "  New   words ", "nope": "x",
                                                "exp2_b2": m.bullet("exp2_b2").text},
                                      "hide": ["exp3_b1"], "unhide": ["exp1_b1"]})
    assert touched
    b = new.bullet("exp2_b1")
    assert b.text == "New words" and b.edited_by_user and b.fact_status == "passed"
    assert not new.bullet("exp2_b2").edited_by_user          # unchanged text is not an edit
    assert new.bullet("exp3_b1").hidden and not new.bullet("exp1_b1").hidden
    assert not m.bullet("exp2_b1").edited_by_user            # input not mutated


def test_after_review_routing():
    assert after_review({"revision_instruction": "x"}) == "tailor_writer"
    assert after_review({"revision_instruction": None}) == OUTPUT_NODES


# ------------------------------------------------------------------ cover letter
def test_cover_letter_uses_visible_resume_only_and_recruiter(jake_tex):
    config, llm = cfg()
    out = cover_letter.run(state(jake_tex, recruiter_name="Ana Diaz"), config)
    msgs = llm.calls[0][2]
    human = msgs[1][1]
    assert "<recruiter_name>Ana Diaz</recruiter_name>" in human
    assert "Presented virtually" not in human           # hidden bullet not sent
    assert "Developed a game in Java" in human
    assert out["cover_pdf"] == b"%PDF" and isinstance(out["cover_letter"], CoverLetter)


def test_cover_letter_strips_latex_and_unicode(jake_tex):
    config, _ = cfg({"CoverLetter": lambda m: CoverLetter(
        greeting="Dear Ana,", paragraphs=["I built \\textbf{APIs} → fast.", "  ", "Thanks."])})
    out = cover_letter.run(state(jake_tex), config)
    assert out["cover_letter"].paragraphs == ["I built APIs -> fast.", "Thanks."]


# ------------------------------------------------------------------ interview prep
def test_interview_prep_markdown_and_limit(jake_tex):
    long = "word " * 40

    def handler(messages):
        return InterviewPrep(
            must_know_topics=[f"topic {i} {long}" for i in range(10)],
            keywords=[f"kw{i}" for i in range(20)],
            stories=[Story(bullet_id="exp1_b1", prompt="Tell me about an API you built",
                           star_outline=long),
                     Story(bullet_id="made_up_b9", prompt="Invented", star_outline="x")],
            gaps_to_brush_up=["kafka basics"], questions_to_ask=["How is on-call run?"])
    config, llm = cfg({"InterviewPrep": handler})
    md = interview_prep.run(state(jake_tex), config)["interview_prep_md"]
    assert words(md) <= 450
    assert md.startswith("# Interview prep: Backend Engineer")
    assert "Invented" not in md                          # story for an unknown bullet dropped
    assert "Developed a REST API using FastAPI" in md    # story cites its bullet
    assert "## Questions to ask" in md
    assert '"kafka"' in llm.calls[0][2][1][1]            # gaps passed as data


# ------------------------------------------------------------------ recruiter message
def test_recruiter_message_word_limit_and_tone(jake_tex):
    body = "This is a sentence about my work. " * 40
    config, llm = cfg({"RecruiterMessage": lambda m: RecruiterMessage(subject="Hello there",
                                                                      body=body)})
    out = recruiter_message.run(state(jake_tex, tone="friendly"), config)
    assert words(out["recruiter_message"].body) <= 120
    assert out["recruiter_message"].body.endswith(".")
    assert "Tone: friendly" in llm.calls[0][2][0][1]
    assert llm.calls[0][1] == "fast"


def test_trim_words():
    assert trim_words("one two three", 5) == "one two three"
    assert trim_words("A b c. D e f g h.", 4) == "A b c."
    assert words(trim_words("x " * 200, 120)) <= 120
