"""Shared payloads for the three output nodes (built from the approved resume only)."""
from __future__ import annotations

import json

from copilot.llm import data_block
from copilot.schemas import ResumeModel


def resume_for_letter(resume: ResumeModel) -> str:
    """Visible resume content as plain text: headings, bullets, skills."""
    lines = [f"Name: {resume.header.get('name', '')}"]
    for e in resume.entries:
        heading = " | ".join(v for v in e.heading.values() if v)
        lines.append(f"\n[{e.kind}] {heading}")
        if e.tech:
            lines.append(f"  tech: {', '.join(e.tech)}")
        for b in e.bullets:
            if not b.hidden:
                lines.append(f"  - {b.text}")
    if resume.skills:
        lines.append("\nSkills:")
        lines.extend(f"  {s.category}: {', '.join(s.items)}" for s in resume.skills)
    return data_block("resume", "\n".join(lines))


def bullets_json(resume: ResumeModel, tag: str = "resume_bullets") -> str:
    items = []
    for e in resume.entries:
        heading = " | ".join(v for v in e.heading.values() if v)
        for b in e.bullets:
            if not b.hidden:
                items.append({"id": b.id, "entry": heading, "text": b.text})
    return data_block(tag, json.dumps(items, ensure_ascii=False, indent=1))


def words(text: str) -> int:
    return len(text.split())


def trim_words(text: str, limit: int) -> str:
    """Cut to at most `limit` words, ending at the last full sentence if possible."""
    parts = text.split()
    if len(parts) <= limit:
        return text.strip()
    cut = " ".join(parts[:limit])
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "), cut.rfind(".\n"))
    if cut.endswith((".", "!", "?")):
        return cut
    return cut[: end + 1] if end > len(cut) // 2 else cut.rstrip(",;:") + "..."
