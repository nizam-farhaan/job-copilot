"""Gemini model factory and the one helper every LLM node uses.

The key comes from config["configurable"]["api_key"]; tests and offline runs
inject a fake through config["configurable"]["llm_factory"], so no network.
"""
from __future__ import annotations

import re
import warnings
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Literal, TypeVar

from pydantic import BaseModel

from copilot.config import settings

# Newer Gemini models ignore temperature; the request still works, so don't warn per call.
warnings.filterwarnings("ignore", message=r".*uses fixed sampling defaults.*")

Tier = Literal["fast", "strong"]
T = TypeVar("T", bound=BaseModel)
PROMPTS = Path(__file__).resolve().parent / "prompts"


def get_llm(tier: Tier, api_key: str):
    from langchain_google_genai import ChatGoogleGenerativeAI

    model = settings.fast_model if tier == "fast" else settings.strong_model
    return ChatGoogleGenerativeAI(model=model, google_api_key=api_key,
                                  temperature=0.2 if tier == "strong" else 0,
                                  max_retries=2, timeout=90)


@lru_cache(maxsize=None)
def load_prompt(name: str) -> tuple[str, str]:
    """Return (system, user) templates from prompts/<name>.md.

    The file has a `## System` and a `## User` section; placeholders are `{{var}}`.
    """
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    m = re.search(r"^## System\s*\n(.*?)^## User\s*\n(.*)\Z", text, re.S | re.M)
    if not m:
        raise ValueError(f"prompt {name}.md needs '## System' and '## User' sections")
    return m.group(1).strip(), m.group(2).strip()


def fill(template: str, values: dict[str, Any]) -> str:
    """Replace {{var}} placeholders. Plain replace: user text may contain braces."""
    def repl(m: re.Match) -> str:
        key = m.group(1)
        if key not in values:
            raise KeyError(f"missing prompt value: {key}")
        v = values[key]
        return "" if v is None else str(v)
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", repl, template)


def build_messages(prompt: str, **values: Any) -> list[tuple[str, str]]:
    system, user = load_prompt(prompt)
    return [("system", fill(system, values)), ("human", fill(user, values))]


def _configurable(config: dict | None) -> dict:
    return (config or {}).get("configurable", {}) or {}


def structured_llm(config: dict | None, tier: Tier, schema: type[T]):
    cfg = _configurable(config)
    factory: Callable = cfg.get("llm_factory") or get_llm
    llm = factory(tier, cfg.get("api_key") or "")
    runnable = llm.with_structured_output(schema)
    if hasattr(runnable, "with_retry"):
        runnable = runnable.with_retry(stop_after_attempt=3)
    return runnable


def call_structured(config: dict | None, tier: Tier, schema: type[T], prompt: str,
                    **values: Any) -> T:
    messages = build_messages(prompt, **values)
    out = structured_llm(config, tier, schema).invoke(messages)
    if out is None:
        raise ValueError(f"{prompt}: model returned no structured output")
    if isinstance(out, dict):
        out = schema.model_validate(out)
    return out


def data_block(tag: str, text: str) -> str:
    """Wrap untrusted text as data. Closing tags inside the text are neutralised."""
    safe = (text or "").replace(f"</{tag}>", f"</ {tag}>")
    return f"<{tag}>\n{safe}\n</{tag}>"
