"""Template mode: build a ResumeModel from an ExtractedResume and render our Jake's template.

Also renders the shared header and the cover letter. Every value passes through
`escape`; the only LaTeX here comes from code and templates, never from the LLM.
"""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from copilot.latex.escape import escape
from copilot.latex.parser import comment_mask, strip_comments
from copilot.schemas import (
    Bullet,
    CoverLetter,
    Entry,
    ExtractedResume,
    ResumeModel,
    SkillLine,
)

TEMPLATES = Path(__file__).resolve().parent / "templates"

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES)),
    block_start_string=r"\BLOCK{", block_end_string="}",
    variable_start_string=r"\VAR{", variable_end_string="}",
    comment_start_string=r"\#{", comment_end_string="}",
    trim_blocks=True, lstrip_blocks=True, autoescape=False,
    undefined=StrictUndefined, keep_trailing_newline=True,
)

_PREFIX = {"education": "edu", "experience": "exp", "project": "proj"}
_SAFE_URL = re.compile(r"[A-Za-z0-9./:@\-_?=]+")


@dataclass
class TemplateResult:
    tex: str
    line_map: dict[str, tuple[int, int]] = field(default_factory=dict)


# ------------------------------------------------------------------ model
def model_from_extracted(ext: ExtractedResume) -> ResumeModel:
    counters = {"education": 0, "experience": 0, "project": 0}
    entries: list[Entry] = []
    for x in ext.entries:
        counters[x.kind] += 1
        eid = f"{_PREFIX[x.kind]}{counters[x.kind]}"
        if x.kind == "education":
            heading = {"school": x.organization or x.title, "location": x.location,
                       "degree": x.title if x.organization else "", "dates": x.dates}
        elif x.kind == "project":
            heading = {"name": x.title, "dates": x.dates}
        else:
            heading = {"title": x.title, "dates": x.dates, "company": x.organization,
                       "location": x.location}
        bullets = [
            Bullet(id=f"{eid}_b{i}", original_raw=escape(t), original_text=t.strip(),
                   text=t.strip())
            for i, t in enumerate((b for b in x.bullets if b.strip()), start=1)
        ]
        entries.append(Entry(
            id=eid, kind=x.kind, section=x.section or x.kind.title(), heading=heading,
            heading_raw=[escape(v) for v in _heading_args(x.kind, heading)],
            tech=list(x.tech), tech_raw=[escape(t) for t in x.tech], bullets=bullets))
    skills = [SkillLine(category=s.category, items=list(s.items),
                        items_raw=[escape(i) for i in s.items]) for s in ext.skills if s.items]
    links = [ln for ln in ext.links if ln.strip()]
    contacts = [c for c in [ext.phone, ext.email, *links] if c]
    header = {"name": ext.name, "phone": ext.phone, "email": ext.email,
              "links": " | ".join(links), "contact_line": " | ".join(contacts)}
    return ResumeModel(mode="template", header=header, entries=entries, skills=skills)


def to_template_mode(model: ResumeModel) -> ResumeModel:
    """Detach a natively parsed model from its source file: render with our template.

    Used when the user's Jake-style .tex cannot be compiled safely as-is.
    """
    m = model.model_copy(deep=True)
    for e in m.entries:
        e.heading_raw = [escape(v) for v in _heading_args(e.kind, e.heading)]
        e.tech_raw = [escape(t) for t in e.tech]
        e.tech_span = None
        for b in e.bullets:
            b.original_raw = escape(b.original_text)
            b.span = b.macro_span = None
    for s in m.skills:
        s.items_raw = [escape(i) for i in s.items]
        s.span = None
    return m.model_copy(update={"mode": "template", "source_tex": None, "header_raw": None})


def _heading_args(kind: str, h: dict[str, str]) -> list[str]:
    if kind == "education":
        return [h.get("school", ""), h.get("location", ""), h.get("degree", ""), h.get("dates", "")]
    if kind == "project":
        return [h.get("name", ""), h.get("dates", "")]
    return [h.get("title", ""), h.get("dates", ""), h.get("company", ""), h.get("location", "")]


# ------------------------------------------------------------------ header
def _link_tex(text: str, url: str) -> str:
    if _SAFE_URL.fullmatch(url):
        return r"\href{" + url + r"}{\underline{" + escape(text) + "}}"
    return escape(text)


def header_tex(header: dict[str, str]) -> str:
    """Jake-style centered header from plain header fields."""
    parts: list[str] = []
    if header.get("phone"):
        parts.append(escape(header["phone"]))
    if header.get("email"):
        parts.append(_link_tex(header["email"], "mailto:" + header["email"]))
    for link in filter(None, (s.strip() for s in header.get("links", "").split("|"))):
        url = link if re.match(r"https?://", link) else "https://" + link
        parts.append(_link_tex(link, url))
    name = escape(header.get("name", ""))
    return ("\\begin{center}\n"
            f"    \\textbf{{\\Huge \\scshape {name}}} \\\\ \\vspace{{1pt}}\n"
            f"    \\small {' $|$ '.join(parts)}\n"
            "\\end{center}")


# ------------------------------------------------------------------ resume
def _section_title(name: str) -> str:
    return name.title() if name.isupper() else name


def render_template(model: ResumeModel) -> TemplateResult:
    sections: list[dict] = []
    by_name: dict[str, dict] = {}
    for e in model.entries:
        key = e.section.strip().lower() or e.kind
        if key not in by_name:
            by_name[key] = {"title": escape(_section_title(e.section.strip() or e.kind.title())),
                            "marker": re.sub(r"[^A-Z]", "", e.section.upper()) or "SECTION",
                            "entries": []}
            sections.append(by_name[key])
        bullets = []
        for b in e.bullets:
            line = r"\resumeItem{" + escape(b.text) + "}"
            if b.hidden:
                line = "% " + line
            bullets.append({"id": b.id, "line": line})
        tech = ", ".join(escape(t) for t in e.tech)
        by_name[key]["entries"].append({
            "kind": e.kind, "h": [escape(v) for v in _heading_args(e.kind, e.heading)],
            "tech": tech, "bullets": bullets})
    skills = [{"category": escape(s.category), "list": ", ".join(escape(i) for i in s.items),
               "sep": " \\\\" if i < len(model.skills) - 1 else ""}
              for i, s in enumerate(model.skills)]
    tex = _env.get_template("jake_resume.tex.j2").render(
        preamble_only=False, header=header_tex(model.header), sections=sections, skills=skills)
    line_map: dict[str, tuple[int, int]] = {}
    for n, ln in enumerate(tex.split("\n"), start=1):
        m = re.search(r"% BID:(\S+)\s*$", ln)
        if m:
            line_map[m.group(1)] = (n, n)
    return TemplateResult(tex=tex, line_map=line_map)


def jake_preamble() -> str:
    return _env.get_template("jake_resume.tex.j2").render(
        preamble_only=True, header="", sections=[], skills=[])


# ------------------------------------------------------------------ cover letter
def _native_preamble(source: str) -> str:
    mask = comment_mask(source)
    for m in re.finditer(r"\\begin\{document\}", source):
        if not mask[m.start()]:
            return source[:m.start()]
    return source


def render_cover_tex(model: ResumeModel, letter: CoverLetter, date: str | None = None) -> str:
    from copilot.latex.inject import set_a4

    if model.mode == "native" and model.source_tex:
        preamble = set_a4(_native_preamble(model.source_tex))
        header = model.header_raw or header_tex(model.header)
    else:
        preamble = jake_preamble()
        header = header_tex(model.header)
    if not date:
        today = _dt.date.today()
        date = f"{today.day} {today:%B %Y}"
    return _env.get_template("cover_letter.tex.j2").render(
        preamble=preamble.rstrip(), header=header, date=escape(date),
        greeting=escape(letter.greeting), paragraphs=[escape(p) for p in letter.paragraphs],
        name=escape(model.header.get("name", "")))


def extract_text_from_tex(tex: str) -> str:
    """Plain text of an unknown-macro .tex body, for the LLM to structure."""
    from copilot.latex.parser import to_plain

    body = strip_comments(tex)
    m = re.search(r"\\begin\{document\}(.*?)(\\end\{document\}|$)", body, re.S)
    body = m.group(1) if m else body
    lines = [to_plain(ln) for ln in re.split(r"\\\\|\n|\\item(?![A-Za-z])", body)]
    return "\n".join(ln for ln in lines if ln)
