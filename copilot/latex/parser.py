"""Native-mode parser for resumes written with Jake's macros.

Works on raw offsets so `inject.py` can splice edits back into the user's own
file. Everything inside a `%` comment or inside a `\\newcommand` definition is
ignored.
"""
from __future__ import annotations

import re

from copilot.schemas import Bullet, Entry, ResumeModel, SkillLine


class ParseError(ValueError):
    pass


# ---------------------------------------------------------------- low level
def comment_mask(tex: str) -> bytearray:
    """mask[i] == 1 when tex[i] is inside a comment (from an unescaped % to EOL)."""
    n = len(tex)
    mask = bytearray(n)
    i = 0
    while i < n:
        c = tex[i]
        if c == "\\":
            i += 2                     # escaped char, incl. \% and \\
            continue
        if c == "%":
            j = tex.find("\n", i)
            j = n if j == -1 else j
            mask[i:j] = b"\x01" * (j - i)
            i = j
            continue
        i += 1
    return mask


def strip_comments(tex: str) -> str:
    mask = comment_mask(tex)
    return "".join(c for c, m in zip(tex, mask) if not m)


def _skip_space(tex: str, i: int, mask: bytearray | None) -> int:
    n = len(tex)
    while i < n and (tex[i].isspace() or (mask is not None and mask[i])):
        i += 1
    return i


def read_arg(tex: str, pos: int, mask: bytearray | None = None) -> tuple[int, int, int] | None:
    """Read a `{...}` group at/after `pos` (skipping whitespace and comments).

    Returns (content_start, content_end, after) or None if no group starts there.
    Honours nesting and escaped braces.
    """
    n = len(tex)
    i = _skip_space(tex, pos, mask)
    if i >= n or tex[i] != "{":
        return None
    depth = 0
    j = i
    while j < n:
        if mask is not None and mask[j]:
            j += 1
            continue
        c = tex[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1, j, j + 1
        j += 1
    raise ParseError(f"unbalanced braces from offset {i}")


def _read_opt(tex: str, pos: int, mask: bytearray | None) -> int:
    """Skip one `[...]` optional argument if present; return new position."""
    i = _skip_space(tex, pos, mask)
    if i < len(tex) and tex[i] == "[":
        depth = 0
        while i < len(tex):
            if tex[i] == "[":
                depth += 1
            elif tex[i] == "]":
                depth -= 1
                if depth == 0:
                    return i + 1
            i += 1
    return pos


_DEF_RE = re.compile(r"\\(?:(?:re)?newcommand|providecommand)\*?|\\def(?![A-Za-z])")


def definition_ranges(tex: str, mask: bytearray) -> list[tuple[int, int]]:
    """Ranges of `\\newcommand{\\x}[n]{body}` / `\\def\\x#1{body}` definitions."""
    ranges = []
    for m in _DEF_RE.finditer(tex):
        if mask[m.start()]:
            continue
        i = _skip_space(tex, m.end(), mask)
        try:
            if tex.startswith("{", i):
                got = read_arg(tex, i, mask)
                i = got[2] if got else i
            else:
                nm = re.compile(r"\\[A-Za-z@]+").match(tex, i)
                i = nm.end() if nm else i
            if m.group(0).startswith("\\def"):
                k = tex.find("{", i)
                i = k if k != -1 else i
            else:
                i = _read_opt(tex, i, mask)
                i = _read_opt(tex, i, mask)
            body = read_arg(tex, i, mask)
        except ParseError:
            continue
        if body:
            ranges.append((m.start(), body[2]))
    return ranges


# ---------------------------------------------------------------- plain text
_KEEP = {
    "emph", "textbf", "textit", "underline", "textsc", "texttt", "textrm", "textsf",
    "textmd", "textup", "textsl", "mbox", "text", "uline", "url",
}
_DROP_WITH_ARGS = {"vspace", "hspace", "label", "ref", "cite", "color", "textcolor_",
                   "setlength", "addtolength", "fontsize", "includegraphics", "faicon"}
_SYMBOLS = {
    "textasciitilde": "~", "textasciicircum": "^", "textbackslash": "\\",
    "textbar": "|", "textless": "<", "textgreater": ">", "ldots": "...",
    "textendash": "--", "textemdash": "---", "LaTeX": "LaTeX", "TeX": "TeX",
}


def _group_end(s: str, i: int) -> int:
    """i points at '{'; return index of the matching '}' (or len(s))."""
    depth = 0
    j = i
    while j < len(s):
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return len(s)


def _next_group(s: str, i: int) -> tuple[str, int] | None:
    j = i
    while j < len(s) and s[j] in " \t":
        j += 1
    if j < len(s) and s[j] == "{":
        e = _group_end(s, j)
        return s[j + 1:e], e + 1
    return None


def to_plain(s: str) -> str:
    """Plain text of a LaTeX snippet (see LLD 'Plain text')."""
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == "\\":
            if i + 1 < n and not s[i + 1].isalpha():
                ch = s[i + 1]
                if ch in "&%$#_{}":
                    out.append(ch)
                elif ch in "\\ ,;:!":
                    out.append(" ")
                i += 2
                continue
            m = re.compile(r"[A-Za-z]+\*?").match(s, i + 1)
            name = m.group(0) if m else ""
            j = m.end() if m else i + 1
            if name in _SYMBOLS:
                out.append(_SYMBOLS[name])
                g = _next_group(s, j)
                if g is not None and g[0] == "":
                    j = g[1]
                i = j
                continue
            if name == "href":
                g1 = _next_group(s, j)
                if g1:
                    g2 = _next_group(s, g1[1])
                    if g2:
                        out.append(to_plain(g2[0]))
                        i = g2[1]
                        continue
                    i = g1[1]
                    continue
                i = j
                continue
            if name.rstrip("*") in _DROP_WITH_ARGS:
                g = _next_group(s, j)
                while g is not None:
                    j = g[1]
                    g = _next_group(s, j)
                i = j
                continue
            if name in _KEEP:
                g = _next_group(s, j)
                if g:
                    out.append(to_plain(g[0]))
                    i = g[1]
                    continue
            # any other command: drop the command word itself, keep following text
            out.append(" ")
            i = j
            continue
        if c == "%":
            k = s.find("\n", i)
            i = n if k == -1 else k
            continue
        if c in "{}$":
            i += 1
            continue
        if c == "~":
            out.append(" ")
            i += 1
            continue
        out.append(c)
        i += 1
    text = "".join(out)
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------- items
def split_top_level(s: str, sep: str = ",") -> list[tuple[int, int]]:
    """Spans of items split on `sep` outside (), [] and {} (and not escaped)."""
    spans, depth, start, i = [], 0, 0, 0
    while i < len(s):
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c in "({[":
            depth += 1
        elif c in ")}]":
            depth = max(0, depth - 1)
        elif c == sep and depth == 0:
            spans.append((start, i))
            start = i + 1
        i += 1
    spans.append((start, len(s)))
    out = []
    for a, b in spans:
        while a < b and s[a].isspace():
            a += 1
        while b > a and s[b - 1].isspace():
            b -= 1
        if b > a:
            out.append((a, b))
    return out


# ---------------------------------------------------------------- top level
_TOKEN_RE = re.compile(
    r"\\(section|resumeSubheading|resumeSubSubheading|resumeProjectHeading|resumeItem)"
    r"(?![A-Za-z])\*?"
)
_PREFIX = {"education": "edu", "experience": "exp", "project": "proj"}


class _Scanner:
    def __init__(self, tex: str):
        self.tex = tex
        self.mask = comment_mask(tex)
        self.defs = definition_ranges(tex, self.mask)

    def usable(self, pos: int) -> bool:
        if self.mask[pos]:
            return False
        return not any(a <= pos < b for a, b in self.defs)

    def tokens(self):
        for m in _TOKEN_RE.finditer(self.tex):
            if self.usable(m.start()):
                yield m

    def find(self, pattern: str, start: int = 0, end: int | None = None):
        rx = re.compile(pattern)
        end = len(self.tex) if end is None else end
        for m in rx.finditer(self.tex, start, end):
            if self.usable(m.start()):
                return m
        return None

    def arg(self, pos: int) -> tuple[int, int, int]:
        got = read_arg(self.tex, pos, self.mask)
        if got is None:
            raise ParseError(f"expected '{{' at offset {pos}")
        return got


def is_native(tex: str) -> bool:
    """True when the file uses Jake's \\resumeSubheading and \\resumeItem for real."""
    sc = _Scanner(tex)
    names = {m.group(1) for m in sc.tokens()}
    return "resumeSubheading" in names and "resumeItem" in names


def _parse_header(sc: _Scanner) -> tuple[dict[str, str], str | None]:
    m = sc.find(r"\\begin\{center\}")
    if not m:
        return {}, None
    e = sc.find(r"\\end\{center\}", m.end())
    if not e:
        return {}, None
    raw = sc.tex[m.start():e.end()]
    body_start, body_end = m.end(), e.start()
    header: dict[str, str] = {}
    rest_start = body_start
    tb = sc.find(r"\\textbf(?![A-Za-z])", body_start, body_end)
    if tb:
        a, b, after = sc.arg(tb.end())
        header["name"] = to_plain(sc.tex[a:b])
        rest_start = after
    rest = strip_comments(sc.tex[rest_start:body_end])
    contacts = [to_plain(p) for p in rest.split("$|$")]
    contacts = [c for c in contacts if c]
    links = []
    for c in contacts:
        if "@" in c and "email" not in header and " " not in c:
            header["email"] = c
        elif re.fullmatch(r"\+?[\d][\d\s().\-]{5,}", c) and "phone" not in header:
            header["phone"] = c
        else:
            links.append(c)
    header["links"] = " | ".join(links)
    header["contact_line"] = " | ".join(contacts)
    return header, raw


def _parse_skills(sc: _Scanner, start: int, end: int) -> list[SkillLine]:
    tex = sc.tex
    skills: list[SkillLine] = []
    pos = start
    while True:
        m = sc.find(r"\\textbf(?![A-Za-z])", pos, end)
        if not m:
            break
        ca, cb, after = sc.arg(m.end())
        category = to_plain(tex[ca:cb]).rstrip(":").strip()
        nxt = read_arg(tex, after, sc.mask)
        if nxt is not None and nxt[0] - 1 == _skip_space(tex, after, sc.mask):
            ia, ib, pos = nxt
        else:  # unbraced variant: "\textbf{Cat}: a, b \\"
            ia = after
            stop = re.compile(r"\\\\|\n|\\textbf").search(tex, after, end)
            ib = stop.start() if stop else end
            pos = ib
        # skip leading ":" and whitespace
        while ia < ib and tex[ia] in " \t\n:":
            ia += 1
        while ib > ia and tex[ib - 1].isspace():
            ib -= 1
        raw = tex[ia:ib]
        spans = split_top_level(raw)
        items_raw = [raw[a:b] for a, b in spans]
        if items_raw:
            skills.append(SkillLine(category=category, items=[to_plain(x) for x in items_raw],
                                    items_raw=items_raw, span=(ia, ib)))
    return skills


def parse_native(tex: str) -> ResumeModel:
    sc = _Scanner(tex)
    header, header_raw = _parse_header(sc)

    entries: list[Entry] = []
    counters = {"education": 0, "experience": 0, "project": 0}
    sections: list[tuple[int, int, str]] = []   # (token start, body start, name)
    section = ""
    current: Entry | None = None

    def new_entry(kind: str, heading: dict, heading_raw: list[str]) -> Entry:
        counters[kind] += 1
        e = Entry(id=f"{_PREFIX[kind]}{counters[kind]}", kind=kind, section=section,
                  heading=heading, heading_raw=heading_raw, bullets=[])
        entries.append(e)
        return e

    for m in sc.tokens():
        name = m.group(1)
        if read_arg(tex, m.end(), sc.mask) is None:
            continue                    # e.g. 	itleformat{\section}: a mention, not a use
        if name == "section":
            a, b, after = sc.arg(m.end())
            section = to_plain(tex[a:b])
            sections.append((m.start(), after, section))
            current = None
            continue
        if name == "resumeSubheading":
            spans = []
            pos = m.end()
            for _ in range(4):
                a, b, pos = sc.arg(pos)
                spans.append((a, b))
            raw = [tex[a:b] for a, b in spans]
            plain = [to_plain(r) for r in raw]
            if "education" in section.lower():
                kind = "education"
                heading = dict(zip(["school", "location", "degree", "dates"], plain))
            else:
                kind = "project" if "project" in section.lower() else "experience"
                heading = dict(zip(["title", "dates", "company", "location"], plain))
            current = new_entry(kind, heading, raw)
            continue
        if name == "resumeSubSubheading":
            a1, b1, pos = sc.arg(m.end())
            a2, b2, pos = sc.arg(pos)
            prev = next((e for e in reversed(entries) if e.kind == "experience"), None)
            heading = {
                "title": to_plain(tex[a1:b1]), "dates": to_plain(tex[a2:b2]),
                "company": prev.heading.get("company", "") if prev else "",
                "location": prev.heading.get("location", "") if prev else "",
            }
            current = new_entry("experience", heading, [tex[a1:b1], tex[a2:b2]])
            continue
        if name == "resumeProjectHeading":
            a1, b1, pos = sc.arg(m.end())
            a2, b2, pos = sc.arg(pos)
            title_raw = tex[a1:b1]
            tb = sc.find(r"\\textbf(?![A-Za-z])", a1, b1)
            if tb:
                na, nb, _ = sc.arg(tb.end())
                pname = to_plain(tex[na:nb])
            else:
                bar = title_raw.find("$|$")
                pname = to_plain(title_raw if bar == -1 else title_raw[:bar])
            current = new_entry("project", {"name": pname, "dates": to_plain(tex[a2:b2])},
                                [title_raw, tex[a2:b2]])
            bar = tex.find("$|$", a1, b1)
            em = sc.find(r"\\emph(?![A-Za-z])", bar, b1) if bar != -1 else None
            if em:
                ta, tb2, _ = sc.arg(em.end())
                spans = split_top_level(tex[ta:tb2])
                current.tech_raw = [tex[ta + x:ta + y] for x, y in spans]
                current.tech = [to_plain(t) for t in current.tech_raw]
                current.tech_span = (ta, tb2)
            continue
        if name == "resumeItem":
            a, b, after = sc.arg(m.end())
            if current is None:
                continue                # bullet outside any entry: left untouched
            raw = tex[a:b]
            plain = to_plain(raw)
            current.bullets.append(Bullet(
                id=f"{current.id}_b{len(current.bullets) + 1}", original_raw=raw,
                original_text=plain, text=plain, span=(a, b), macro_span=(m.start(), after)))

    skills: list[SkillLine] = []
    doc_end = sc.find(r"\\end\{document\}")
    for idx, (_, body_start, sname) in enumerate(sections):
        if "skill" not in sname.lower():
            continue
        end = sections[idx + 1][0] if idx + 1 < len(sections) else (
            doc_end.start() if doc_end else len(tex))
        skills.extend(_parse_skills(sc, body_start, end))

    return ResumeModel(mode="native", source_tex=tex, header=header, header_raw=header_raw,
                       entries=entries, skills=skills)
