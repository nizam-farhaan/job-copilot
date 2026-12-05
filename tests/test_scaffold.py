from pathlib import Path

import pytest
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4

from copilot.config import Settings, load_settings
from copilot.schemas import Bullet, EditPlan, Entry, ResumeModel, SkillLine
from copilot.state import CopilotState

ROOT = Path(__file__).resolve().parent.parent

ENV_KEYS = [
    "GEMINI_FAST_MODEL", "GEMINI_STRONG_MODEL", "GEMINI_API_KEY_DEV", "MAX_JD_CHARS",
    "LANGSMITH_TRACING", "GEMINI_FALLBACK_KEY",
]


@pytest.fixture
def clean_env(monkeypatch):
    for k in ENV_KEYS:
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


def test_settings_defaults_without_env_file(clean_env):
    s = load_settings(env_file=None)
    assert s.max_jd_chars == 20000 and s.min_jd_chars == 300
    assert s.compile_timeout_s == 20 and s.max_fact_retries == 2 and s.max_fit_passes == 3
    assert s.langsmith_hide_inputs and s.langsmith_hide_outputs


def test_settings_load_from_env_file(clean_env, tmp_path):
    f = tmp_path / ".env"
    f.write_text("GEMINI_FAST_MODEL=flash-x\nMAX_JD_CHARS=123\nLANGSMITH_TRACING=true\n"
                 "GEMINI_API_KEY_DEV=secret-value\n")
    s = load_settings(f)
    assert s.fast_model == "flash-x" and s.max_jd_chars == 123 and s.langsmith_tracing
    assert s.dev_key == "secret-value"


def test_env_vars_override_env_file(clean_env, tmp_path):
    f = tmp_path / ".env"
    f.write_text("MAX_JD_CHARS=123\n")
    clean_env.setenv("MAX_JD_CHARS", "999")
    assert load_settings(f).max_jd_chars == 999


def test_settings_repr_masks_keys(clean_env, tmp_path):
    f = tmp_path / ".env"
    f.write_text("GEMINI_API_KEY_DEV=supersecret\nGEMINI_FALLBACK_KEY=othersecret\n")
    s = load_settings(f)
    assert "supersecret" not in repr(s) and "othersecret" not in str(s)


def test_settings_frozen():
    with pytest.raises(Exception):
        Settings().max_jd_chars = 1  # type: ignore[misc]


def _model() -> ResumeModel:
    b1 = Bullet(id="exp1_b1", original_raw="Built X", original_text="Built X", text="Built X")
    b2 = Bullet(id="exp1_b2", original_raw="Ran Y", original_text="Ran Y", text="Ran Y",
                hidden=True)
    e = Entry(id="exp1", kind="experience", section="Experience",
              heading={"title": "Engineer", "company": "Acme"}, bullets=[b1, b2])
    return ResumeModel(mode="template", entries=[e],
                       skills=[SkillLine(category="Languages", items=["Python", "Go"])])


def test_resume_model_helpers():
    m = _model()
    assert [b.id for b in m.all_bullets()] == ["exp1_b1", "exp1_b2"]
    assert m.bullet("exp1_b2").text == "Ran Y"
    assert m.entry_of("exp1_b2").id == "exp1"
    vis = m.visible_text()
    assert "Built X" in vis and "Ran Y" not in vis and "Python" in vis and "Acme" in vis
    assert "Ran Y" in m.full_original_text()
    with pytest.raises(KeyError):
        m.bullet("nope")


def test_resume_model_roundtrip_json():
    m = _model()
    assert ResumeModel.model_validate_json(m.model_dump_json()) == m


def test_edit_plan_defaults():
    p = EditPlan()
    assert p.bullet_edits == [] and p.change_log == []


def test_state_has_errors_reducer():
    ann = CopilotState.__annotations__["errors"]
    assert "operator.add" in str(ann) or "add" in str(getattr(ann, "__metadata__", ""))


def test_sample_pdf_exists_and_is_one_a4_page():
    pdf = ROOT / "samples" / "case2" / "resume.pdf"
    assert pdf.exists(), "run python scripts/make_sample_pdf.py"
    reader = PdfReader(str(pdf))
    assert len(reader.pages) == 1
    box = reader.pages[0].mediabox
    assert abs(float(box.width) - A4[0]) < 1 and abs(float(box.height) - A4[1]) < 1
    text = reader.pages[0].extract_text()
    assert "PRIYA NAIR" in text and "Kafka" in text and "LedgerLite" in text
