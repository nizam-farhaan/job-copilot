"""`render_resume(model)`: the one public render entry point.

Used by the graph's render node and by the Review page's Re-render button.
Escapes, injects (native) or templates (template mode), compiles, then:
  * compile error -> revert the changed bullet on the error line, recompile;
  * more than one page -> hide the lowest-relevance bullet, recompile
    (max MAX_FIT_PASSES).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from copilot.config import settings
from copilot.latex.compile import CompileResult, compile_tex
from copilot.latex.convert import render_cover_tex, render_template
from copilot.latex.inject import inject, set_a4
from copilot.schemas import Bullet, CoverLetter, ResumeModel


@dataclass
class RenderResult:
    tex: str
    pdf: bytes | None
    page_count: int
    notes: list[str] = field(default_factory=list)
    model: ResumeModel | None = None

    @property
    def ok(self) -> bool:
        return self.pdf is not None


def build_tex(model: ResumeModel) -> tuple[str, dict[str, tuple[int, int]]]:
    if model.mode == "native":
        r = inject(model)
    else:
        r = render_template(model)
    return r.tex, r.line_map


def _revert(b: Bullet, note: str, notes: list[str]) -> None:
    b.text = b.original_text
    b.changed = False
    b.fact_status = "reverted"
    b.fact_issue = note
    notes.append(f"{b.id}: {note}; original text restored")


def _bullet_at_line(model: ResumeModel, line_map: dict, line: int | None) -> Bullet | None:
    if line is None:
        return None
    for bid, (l1, l2) in line_map.items():
        if l1 <= line <= l2:
            b = model.bullet(bid)
            if b.text != b.original_text:
                return b
    return None


def pick_bullet_to_hide(model: ResumeModel) -> Bullet | None:
    """Lowest relevance among visible, non-user-edited bullets.

    Ties: the last one in its entry. Never the last visible bullet of an entry.
    """
    cands = []
    for gi, e in enumerate(model.entries):
        visible = [b for b in e.bullets if not b.hidden]
        if len(visible) <= 1:
            continue
        for idx, b in enumerate(e.bullets):
            if b.hidden or b.edited_by_user:
                continue
            cands.append((b.relevance, -idx, -gi, b.id))
    if not cands:
        return None
    return model.bullet(min(cands)[3])


def render_resume(model: ResumeModel, compiler=compile_tex) -> RenderResult:
    model = model.model_copy(deep=True)
    notes: list[str] = []
    fit_passes = 0
    max_iters = len(model.all_bullets()) + settings.max_fit_passes + 3
    tex = ""
    for _ in range(max_iters):
        tex, line_map = build_tex(model)
        res: CompileResult = compiler(tex)
        if res.refused:
            notes.append(f"Could not compile: {res.reason}")
            return RenderResult(tex, None, 0, notes, model)
        if not res.ok:
            b = _bullet_at_line(model, line_map, res.error_line)
            if b is not None:
                _revert(b, "LaTeX compile error", notes)
                continue
            changed = [b for b in model.all_bullets() if b.text != b.original_text]
            if changed:
                for b in changed:
                    _revert(b, "compile error not traced to one bullet", notes)
                continue
            if model.mode == "native" and model.source_tex:
                orig = set_a4(model.source_tex)
                res2 = compiler(orig)
                if res2.ok:
                    notes.append("Compile failed; showing your original file unchanged")
                    return RenderResult(orig, res2.pdf, res2.page_count, notes, model)
            notes.append(f"Could not compile ({res.reason}); see log")
            return RenderResult(tex, None, 0, notes, model)
        if res.page_count > 1 and fit_passes < settings.max_fit_passes:
            b = pick_bullet_to_hide(model)
            if b is not None:
                b.hidden = True
                fit_passes += 1
                notes.append(f"{b.id}: hidden to fit one page (relevance {b.relevance:.2f})")
                continue
        if res.page_count > 1:
            notes.append(f"Still {res.page_count} pages after {fit_passes} trimming passes; "
                         "hide or shorten a bullet")
        return RenderResult(tex, res.pdf, res.page_count, notes, model)
    notes.append("Render gave up after too many attempts")
    return RenderResult(tex, None, 0, notes, model)


def render_cover_letter(model: ResumeModel, letter: CoverLetter, date: str | None = None,
                        compiler=compile_tex) -> RenderResult:
    tex = render_cover_tex(model, letter, date)
    res = compiler(tex)
    notes = [] if res.ok else [f"Cover letter did not compile: {res.reason}"]
    if res.ok and res.page_count > 1:
        notes.append(f"Cover letter is {res.page_count} pages")
    return RenderResult(tex, res.pdf if res.ok else None, res.page_count, notes, model)
