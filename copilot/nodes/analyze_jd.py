"""analyze_jd: fast model -> JDAnalysis, skills normalised to lowercase canonical names."""
from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from copilot.llm import call_structured, data_block
from copilot.schemas import JDAnalysis
from copilot.services.scoring import normalize


def _clean(items: list[str]) -> list[str]:
    return list(dict.fromkeys(n for n in (normalize(i) for i in items) if n))


def analyze(jd_text: str, config: dict | None) -> JDAnalysis:
    jd = call_structured(config, "fast", JDAnalysis, "analyze_jd",
                         job_description=data_block("job_description", jd_text))
    must = _clean(jd.must_have)
    nice = [s for s in _clean(jd.nice_to_have) if s not in must]
    return jd.model_copy(update={
        "must_have": must, "nice_to_have": nice,
        "keywords": _clean(jd.keywords),
        "role": jd.role.strip(), "company": (jd.company or "").strip() or None,
    })


def run(state: dict, config: RunnableConfig = None) -> dict:  # type: ignore[assignment]
    return {"jd": analyze(state["jd_text"], config)}
