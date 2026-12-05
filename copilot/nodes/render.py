"""render: calls latex.render.render_resume (fit to one page, recover from compile errors)."""
from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from copilot.latex.compile import compile_tex
from copilot.latex.render import render_resume


def run(state: dict, config: RunnableConfig = None) -> dict:  # type: ignore[assignment]
    # test hook: a fake compiler can be injected the same way as the fake LLM
    compiler = ((config or {}).get("configurable") or {}).get("compiler") or compile_tex
    try:
        res = render_resume(state["resume"], compiler=compiler)
    except RuntimeError as exc:          # no pdflatex available
        return {"tex": "", "pdf": None, "page_count": 0, "render_notes": [str(exc)],
                "errors": [f"render: {exc}"]}
    out = {"tex": res.tex, "pdf": res.pdf, "page_count": res.page_count,
           "render_notes": res.notes, "resume": res.model}
    if not res.ok:
        out["errors"] = ["render: " + (res.notes[-1] if res.notes else "compile failed")]
    return out
