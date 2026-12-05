"""LangSmith tracing with masking, plus local token counting.

* Every string in traced inputs/outputs is replaced by "[masked]" (numbers, booleans and
  keys stay), so node names, timings, token counts and scores are visible but resume
  and JD text never leave the process. Controlled by LANGSMITH_HIDE_INPUTS/OUTPUTS.
* We pass our own LangChainTracer, so LangChain does not add an unmasked default one.
* Metadata and tags carry ids and numbers only: never the key or any text.
"""
from __future__ import annotations

import uuid
import warnings
from typing import Any

from langchain_core.callbacks import UsageMetadataCallbackHandler

from copilot.config import settings

MASK = "[masked]"


def mask(data: Any) -> Any:
    """Recursively replace every string value with MASK; keep structure and numbers."""
    if isinstance(data, str):
        return MASK if data else data
    if isinstance(data, dict):
        return {k: mask(v) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [mask(v) for v in data]
    if isinstance(data, (bytes, bytearray)):
        return MASK
    if isinstance(data, (int, float, bool)) or data is None:
        return data
    return MASK                      # pydantic models, messages, anything else


def tracing_enabled() -> bool:
    return bool(settings.langsmith_tracing and settings.langsmith_api_key)


_client = None


def client():
    global _client
    if _client is None and tracing_enabled():
        from langsmith import Client
        _client = Client(
            api_key=settings.langsmith_api_key,
            hide_inputs=mask if settings.langsmith_hide_inputs else None,
            hide_outputs=mask if settings.langsmith_hide_outputs else None,
        )
    return _client


class RunTracking:
    """Callbacks + ids for one graph call (one stream until pause or end)."""

    def __init__(self, thread_id: str, key_source: str, input_kind: str):
        self.run_id = uuid.uuid4()
        self.usage = UsageMetadataCallbackHandler()
        self.tracer = None
        self.tags = ["v1", key_source]
        self.metadata = {"thread_id": thread_id, "input_kind": input_kind}
        if tracing_enabled():
            from langchain_core.tracers import LangChainTracer
            self.tracer = LangChainTracer(project_name=settings.langsmith_project,
                                          client=client(), tags=self.tags,
                                          metadata=self.metadata)

    def config(self, configurable: dict) -> dict:
        callbacks = [self.usage] + ([self.tracer] if self.tracer else [])
        return {"configurable": configurable, "callbacks": callbacks, "run_name": "copilot_run",
                "run_id": self.run_id, "tags": self.tags, "metadata": self.metadata}

    def tokens(self) -> dict[str, int]:
        total = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        for usage in self.usage.usage_metadata.values():
            for k in total:
                total[k] += int(usage.get(k, 0) or 0)
        return total

    def trace_url(self) -> str | None:
        if not self.tracer:
            return None
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")      # SDK deprecation; URL format unchanged
                return self.tracer.get_run_url()
        except Exception:  # noqa: BLE001 - a missing link is not an error
            return None


def run_numbers(values: dict) -> dict[str, float]:
    """The numbers attached to a finished run (no text)."""
    resume = values.get("resume")
    bullets = resume.all_bullets() if resume else []
    return {
        "score_before": float(values.get("score_before") or 0),
        "score_after": float(values.get("score_after") or 0),
        "prominence_before": float(values.get("prominence_before") or 0),
        "prominence_after": float(values.get("prominence_after") or 0),
        "retries_total": float(sum((values.get("retry_counts") or {}).values())),
        "reverted_count": float(sum(1 for b in bullets if b.fact_status == "reverted")),
        "page_count": float(values.get("page_count") or 0),
        "compile_ok": float(bool(values.get("pdf")) and values.get("page_count") == 1),
    }


def attach_numbers(run_id: uuid.UUID, values: dict, extra: dict | None = None) -> None:
    """Attach run numbers to the root trace as feedback scores. Best effort."""
    c = client()
    if c is None:
        return
    numbers = {**run_numbers(values), **(extra or {})}
    project_id = _project_id()
    for key, score in numbers.items():
        try:
            c.create_feedback(run_id, key=key, score=score, project_id=project_id)
        except Exception:  # noqa: BLE001 - tracing must never break a run
            pass


_project = {"id": None}


def _project_id():
    if _project["id"] is None and client() is not None:
        try:
            _project["id"] = client().read_project(project_name=settings.langsmith_project).id
        except Exception:  # noqa: BLE001
            return None
    return _project["id"]


def flush() -> None:
    c = client()
    if c is not None:
        try:
            c.flush()
        except Exception:  # noqa: BLE001
            pass
