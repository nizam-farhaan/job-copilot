"""cover_letter: strong model -> CoverLetter, rendered with the matching template (1 page).

Results-page revisions call `run(values, config, instruction=...)` directly; the
graph is not re-run.
"""
from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from copilot.latex.compile import compile_tex
from copilot.latex.escape import normalize_unicode
from copilot.latex.render import render_cover_letter
from copilot.llm import call_structured, data_block
from copilot.nodes.outputs_common import resume_for_letter
from copilot.nodes.tailor_writer import strip_latex
from copilot.schemas import CoverLetter


def generate(state: dict, config, instruction: str | None = None) -> CoverLetter:
    previous: CoverLetter | None = state.get("cover_letter") if instruction else None
    letter = call_structured(
        config, "strong", CoverLetter, "cover_letter",
        recruiter_name=state.get("recruiter_name") or "",
        job_analysis=data_block("job_analysis", state["jd"].model_dump_json(indent=1)),
        job_description=data_block("job_description", state.get("jd_text", "")),
        resume=resume_for_letter(state["resume"]),
        previous_letter=data_block("previous_letter", "\n\n".join(
            [previous.greeting, *previous.paragraphs]) if previous else ""),
        revision_instruction=instruction or "",
    )
    paragraphs = [strip_latex(normalize_unicode(p)) for p in letter.paragraphs if p.strip()]
    greeting = strip_latex(letter.greeting) or "Dear Hiring Team,"
    return CoverLetter(greeting=greeting, paragraphs=paragraphs[:5])


def run(state: dict, config: RunnableConfig = None,  # type: ignore[assignment]
        instruction: str | None = None) -> dict:
    letter = generate(state, config, instruction)
    compiler = ((config or {}).get("configurable") or {}).get("compiler") or compile_tex
    out: dict = {"cover_letter": letter}
    try:
        res = render_cover_letter(state["resume"], letter, compiler=compiler)
        out["cover_pdf"] = res.pdf
        if not res.ok:
            out["errors"] = ["cover_letter: " + "; ".join(res.notes)]
    except RuntimeError as exc:
        out["cover_pdf"] = None
        out["errors"] = [f"cover_letter: {exc}"]
    return out
