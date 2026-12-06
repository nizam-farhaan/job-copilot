"""Streamlit UI flow with AppTest, using the offline fake LLM (COPILOT_FAKE_LLM=1)."""
import os

os.environ["COPILOT_FAKE_LLM"] = "1"

import pytest  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from copilot.services import keys  # noqa: E402
from tests.conftest import ROOT, SAMPLES  # noqa: E402

APP = str(ROOT / "app.py")
TIMEOUT = 60


def resume_file(n: int) -> tuple[str, bytes]:
    d = SAMPLES / f"case{n}"
    p = next(p for p in (d / "resume.tex", d / "resume.pdf", d / "resume.txt") if p.exists())
    return p.name, p.read_bytes()


def start(n: int = 1) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=TIMEOUT).run()
    assert not at.exception
    name, data = resume_file(n)
    at.file_uploader(key="resume_file").upload(name, data).run()
    at.text_area(key="jd_paste").set_value((SAMPLES / f"case{n}" / "jd.txt").read_text(
        encoding="utf-8")).run()
    assert not at.exception
    return at


def to_review(at: AppTest) -> AppTest:
    at.button(key="tailor").click().run()        # callback sets stage=running, rerun runs graph
    for _ in range(3):
        if at.session_state["stage"] != "running":
            break
        at.run()
    assert not at.exception, at.exception
    assert at.session_state["stage"] == "review", at.session_state["error"]
    return at


def finish(at: AppTest, button_key: str) -> AppTest:
    at.button(key=button_key).click().run()
    for _ in range(3):
        if at.session_state["stage"] != "running":
            break
        at.run()
    assert not at.exception, at.exception
    return at


def test_upload_page_renders_and_tailor_disabled_until_ready():
    at = AppTest.from_file(APP, default_timeout=TIMEOUT).run()
    assert not at.exception
    assert at.session_state["stage"] == "upload"
    assert at.button(key="tailor").disabled
    labels = {w.label for w in at.text_input}
    assert {"Job post URL", "Recruiter name (optional)", "Gemini API key (optional)"} <= labels


def test_short_jd_keeps_button_disabled():
    at = AppTest.from_file(APP, default_timeout=TIMEOUT).run()
    name, data = resume_file(1)
    at.file_uploader(key="resume_file").upload(name, data).run()
    at.text_area(key="jd_paste").set_value("too short").run()
    assert at.button(key="tailor").disabled


@pytest.mark.parametrize("n", [1, 2, 3])
def test_full_flow_approve_reaches_results(n):
    at = to_review(start(n))
    rnd = at.session_state["review_round"]
    assert sum(1 for t in at.text_area if (t.key or "").startswith("txt_")) >= 8
    at = finish(at, f"approve_{rnd}")
    assert at.session_state["stage"] == "results"
    codes = [c.value for c in at.code]
    assert any(v.startswith("# Interview prep") for v in codes)          # copy-as-text expander
    rendered = [m.value for m in at.markdown if "Interview prep:" in m.value]
    assert rendered and rendered[0].startswith("#### Interview prep:")   # rendered, card-sized
    assert any(b.label == "Download .md" for b in at.get("download_button"))
    assert any(v.startswith("Subject:") for v in codes)
    assert len(at.metric) >= 2


def test_review_edit_survives_revise_then_approve():
    at = to_review(start(1))
    rnd = at.session_state["review_round"]
    at.text_area(key=f"txt_exp2_b1_{rnd}").set_value("Set up campus computers with managers").run()
    at.text_input(key=f"instr_{rnd}").set_value("Focus on APIs").run()
    at = finish(at, f"revise_{rnd}")
    assert at.session_state["stage"] == "review"
    rnd2 = at.session_state["review_round"]
    assert rnd2 == rnd + 1
    assert at.text_area(key=f"txt_exp2_b1_{rnd2}").value == "Set up campus computers with managers"
    at = finish(at, f"approve_{rnd2}")
    assert at.session_state["stage"] == "results"
    values = at.session_state["graph"].get_state(
        {"configurable": {"thread_id": at.session_state["thread_id"]}}).values
    b = values["resume"].bullet("exp2_b1")
    assert b.edited_by_user and b.text == "Set up campus computers with managers"


def test_hide_toggle_is_sent_on_approve():
    at = to_review(start(1))
    rnd = at.session_state["review_round"]
    at.toggle(key=f"hide_exp3_b6_{rnd}").set_value(True).run()
    at = finish(at, f"approve_{rnd}")
    values = at.session_state["graph"].get_state(
        {"configurable": {"thread_id": at.session_state["thread_id"]}}).values
    assert values["resume"].bullet("exp3_b6").hidden


def test_gap_skill_pills_add_ticked_skills_and_plan_covers_the_rest():
    at = to_review(start(1))
    rnd = at.session_state["review_round"]
    pills = at.pills(key=f"addskills_{rnd}")
    assert len(pills.options) >= 1 and not at.exception
    from copilot.services.scoring import gap_options
    graph_values = at.session_state["graph"].get_state(
        {"configurable": {"thread_id": at.session_state["thread_id"]}}).values
    pick = gap_options(graph_values["missing"])[-1]            # raw option value
    pills.set_value([pick]).run()
    at = finish(at, f"approve_{rnd}")
    assert at.session_state["stage"] == "results"
    values = at.session_state["graph"].get_state(
        {"configurable": {"thread_id": at.session_state["thread_id"]}}).values
    added = values["resume"].skills[-1]
    assert added.added_by_user and len(added.items) == 1
    assert values["score_after"] > values["score_before"]
    prep = values["interview_prep_md"]
    assert f"### {added.items[0]}" not in prep
    if values["missing"]:
        assert "## Learning plan" in prep
    shown = " ".join(m.value for m in at.markdown)      # st.badge renders as markdown
    assert "Added by you:" in shown


def test_start_over_returns_to_upload():
    at = to_review(start(3))
    at.button(key="start_over").click().run()
    assert at.session_state["stage"] == "upload"
    assert not at.exception


# ------------------------------------------------------------------ fallback key limits
def test_reserve_fallback_run_session_and_daily_caps(monkeypatch):
    import dataclasses
    keys._reset_daily_for_tests()
    monkeypatch.setattr(keys, "settings", dataclasses.replace(
        keys.settings, fallback_runs_per_session=2, fallback_daily_cap=3))
    s1, s2 = {}, {}
    assert keys.reserve_fallback_run(s1) == (True, None)
    assert keys.reserve_fallback_run(s1) == (True, None)
    ok, reason = keys.reserve_fallback_run(s1)
    assert not ok and "own Gemini key" in reason
    assert keys.reserve_fallback_run(s2)[0]                  # daily count now 3
    ok, reason = keys.reserve_fallback_run(s2)
    assert not ok and "today's limit" in reason
    keys._reset_daily_for_tests()


@pytest.mark.parametrize("msg,source,expect", [
    ("429 RESOURCE_EXHAUSTED quota", "user", "Your Gemini key hit its limit"),
    ("429 RESOURCE_EXHAUSTED quota", "fallback", "Shared key is busy, add your own key"),
    ("400 API key not valid. Please pass a valid API key.", "user", "rejected"),
    ("weird failure", "user", "Something went wrong"),
])
def test_friendly_error(msg, source, expect):
    out = keys.friendly_error(RuntimeError(msg), source)
    assert expect in out


def test_friendly_error_never_echoes_key():
    out = keys.friendly_error(RuntimeError("bad key AIzaSyFAKEKEY123 rejected 403"), "user")
    assert "AIza" not in out
