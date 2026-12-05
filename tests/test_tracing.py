"""Tracing: masking and config shape. No network: no LangSmith client is created here."""
import dataclasses
import uuid

from copilot import tracing
from copilot.latex.parser import parse_native


def test_mask_replaces_every_string_but_keeps_numbers():
    data = {"resume": "Jake Ryan built Kafka", "n": 3, "ok": True, "x": None,
            "nested": [{"text": "secret", "tokens": 120}], "b": b"pdf"}
    out = tracing.mask(data)
    assert out == {"resume": "[masked]", "n": 3, "ok": True, "x": None,
                   "nested": [{"text": "[masked]", "tokens": 120}], "b": "[masked]"}
    assert tracing.mask(parse_native("\\section{x}")) == "[masked]"     # models masked whole


def test_tracing_off_without_key(monkeypatch):
    monkeypatch.setattr(tracing, "settings", dataclasses.replace(
        tracing.settings, langsmith_tracing=True, langsmith_api_key=""))
    assert not tracing.tracing_enabled()
    tr = tracing.RunTracking("t1", "user", "pdf")
    assert tr.tracer is None and tr.trace_url() is None


def test_run_config_carries_ids_not_secrets(monkeypatch):
    monkeypatch.setattr(tracing, "settings", dataclasses.replace(
        tracing.settings, langsmith_tracing=False))
    tr = tracing.RunTracking("thread-9", "fallback", "tex")
    cfg = tr.config({"thread_id": "thread-9", "api_key": "sk-SECRET"})
    assert cfg["run_name"] == "copilot_run" and isinstance(cfg["run_id"], uuid.UUID)
    assert cfg["tags"] == ["v1", "fallback"]
    assert cfg["metadata"] == {"thread_id": "thread-9", "input_kind": "tex"}
    assert "sk-SECRET" not in repr(cfg["metadata"]) + repr(cfg["tags"])
    assert tr.usage in cfg["callbacks"]


def test_run_numbers(jake_tex):
    m = parse_native(jake_tex)
    m.bullet("exp1_b1").fact_status = "reverted"
    nums = tracing.run_numbers({"resume": m, "score_before": 50, "score_after": 50,
                                "prominence_before": 40.0, "prominence_after": 55.5,
                                "retry_counts": {"a": 2, "b": 1}, "pdf": b"%PDF",
                                "page_count": 1})
    assert nums["reverted_count"] == 1 and nums["retries_total"] == 3
    assert nums["compile_ok"] == 1.0 and nums["prominence_after"] == 55.5
    assert all(isinstance(v, float) for v in nums.values())
