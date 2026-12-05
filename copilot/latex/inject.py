"""Native mode: splice the model's edits back into the user's own .tex in one pass."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from copilot.latex.escape import escape
from copilot.latex.parser import comment_mask, split_top_level
from copilot.schemas import Bullet, ResumeModel

_PAPER_RE = re.compile(r"\b(?:letter|legal|executive|a[0-6]|b[0-6])paper\b")


@dataclass
class InjectResult:
    tex: str
    line_map: dict[str, tuple[int, int]] = field(default_factory=dict)  # bullet id -> lines


def set_a4(tex: str) -> str:
    """Force `a4paper` in the first real \\documentclass[...] (replace or add)."""
    mask = comment_mask(tex)
    for m in re.finditer(r"\\documentclass\s*(\[[^\]]*\])?", tex):
        if mask[m.start()]:
            continue
        opts = m.group(1)
        if opts is None:
            return tex[:m.end()] + "[a4paper]" + tex[m.end():]
        inner = opts[1:-1]
        if _PAPER_RE.search(inner):
            first = [True]

            def repl(pm):
                if first[0]:
                    first[0] = False
                    return "a4paper"
                return ""
            inner = _PAPER_RE.sub(repl, inner)
            inner = re.sub(r",\s*,", ",", inner).strip(", ")
        else:
            inner = "a4paper," + inner if inner.strip() else "a4paper"
        return tex[:m.start(1)] + "[" + inner + "]" + tex[m.end(1):]
    return tex


def bullet_macro(b: Bullet, src: str) -> str:
    """Macro for a bullet: source text if untouched, else escaped plain text."""
    if b.text != b.original_text or b.macro_span is None:
        return "\\resumeItem{" + escape(b.text) + "}"
    return src[b.macro_span[0]:b.macro_span[1]]


def _list_changed(raw_now: list[str], span: tuple[int, int] | None, src: str) -> bool:
    if span is None:
        return False
    seg = src[span[0]:span[1]]
    orig = [seg[a:b] for a, b in split_top_level(seg)]
    return raw_now != orig


def inject(model: ResumeModel) -> InjectResult:
    if model.mode != "native" or model.source_tex is None:
        raise ValueError("inject() is for native-mode models only")
    src = model.source_tex
    reps: list[tuple[int, int, str, str | None]] = []   # (start, end, text, bullet id)

    for e in model.entries:
        placed = [b for b in e.bullets if b.macro_span is not None]
        slots = sorted(b.macro_span for b in placed)
        for slot, b in zip(slots, placed):
            macro = bullet_macro(b, src)
            if b.hidden:
                macro = "% " + macro.replace("\r\n", " ").replace("\n", " ")
                eol = src.find("\n", slot[1])
                rest = src[slot[1]: len(src) if eol == -1 else eol]
                if rest.strip():
                    macro += "\n"        # keep whatever followed on that line live
            reps.append((slot[0], slot[1], macro, b.id))
        if e.tech_span and _list_changed(e.tech_raw, e.tech_span, src):
            reps.append((e.tech_span[0], e.tech_span[1], ", ".join(e.tech_raw), None))

    for s in model.skills:
        if s.span and _list_changed(s.items_raw, s.span, src):
            reps.append((s.span[0], s.span[1], ", ".join(s.items_raw), None))

    # Skills the user ticked on Review: a new line after the last existing skills line.
    added = [s for s in model.skills if s.added_by_user and s.span is None and s.items_raw]
    spans = [s.span for s in model.skills if s.span]
    if added and spans:
        last_end = max(spans)[1]
        close = src.find("}", last_end)                 # end of that line's "{: ...}" group
        if close != -1:
            text = "".join(f" \\\\\n     \\textbf{{{escape(s.category)}}}{{: {', '.join(s.items_raw)}}}"
                           for s in added)
            reps.append((close + 1, close + 1, text, None))

    reps.sort(key=lambda r: r[0])
    out: list[str] = []
    line_map: dict[str, tuple[int, int]] = {}
    pos, line = 0, 1
    for start, end, text, bid in reps:
        chunk = src[pos:start]
        out.append(chunk)
        line += chunk.count("\n")
        if bid is not None:
            line_map[bid] = (line, line + text.count("\n"))
        out.append(text)
        line += text.count("\n")
        pos = end
    out.append(src[pos:])
    return InjectResult(tex=set_a4("".join(out)), line_map=line_map)
