"""Code-level fact checks, run before the LLM checker on every changed bullet.

A failure here counts as a fact-check failure (same retry and revert path).
"""
from __future__ import annotations

import re

from copilot.schemas import JDAnalysis
from copilot.services.scoring import ALIASES, augment_text, contains_skill, normalize

MAX_BULLET_CHARS = 220

# a number: digits (with , or . groups), optional unit: % K M B x +
_NUM_RE = re.compile(r"(?<![A-Za-z0-9])(\d+(?:[.,]\d+)*)\s*(%|[kKmMbB](?![A-Za-z])|x(?![A-Za-z]))?")


def numbers(text: str) -> set[str]:
    out = set()
    for m in _NUM_RE.finditer(text):
        digits = m.group(1).replace(",", "")
        unit = (m.group(2) or "").lower()
        out.add(digits + unit)
    return out


def new_numbers(original: str, new: str) -> set[str]:
    return numbers(new) - numbers(original)


def skill_vocab(jd: JDAnalysis | None) -> list[str]:
    vocab = set(ALIASES) | set(ALIASES.values())
    if jd is not None:
        vocab |= {normalize(s) for s in jd.must_have + jd.nice_to_have if s.strip()}
    return sorted(v for v in vocab if v)


def new_skills(original: str, new: str, vocab: list[str]) -> list[str]:
    """Skills named in `new` that `original` does not contain."""
    orig_aug, new_aug = augment_text(original), augment_text(new)
    found = []
    for s in vocab:
        if contains_skill(new_aug, s) and not contains_skill(orig_aug, s):
            found.append(normalize(s))
    return sorted(set(found))


def check_bullet(original_text: str, new_text: str, jd: JDAnalysis | None = None) -> list[str]:
    """Return failure reasons (empty list = pass)."""
    issues: list[str] = []
    new = (new_text or "").strip()
    if not new:
        return ["empty bullet"]
    nn = new_numbers(original_text, new)
    if nn:
        issues.append(f"adds numbers not in the original: {', '.join(sorted(nn))}")
    ns = new_skills(original_text, new, skill_vocab(jd))
    if ns:
        issues.append(f"names tools or skills not in the original bullet: {', '.join(ns)}")
    if len(new) > MAX_BULLET_CHARS:
        issues.append(f"too long ({len(new)} > {MAX_BULLET_CHARS} characters)")
    return issues


def resume_skill_violations(original_resume_text: str, final_text: str,
                            jd: JDAnalysis | None) -> list[str]:
    """Eval check: skills in the final resume that the original resume never had."""
    return new_skills(original_resume_text, final_text, skill_vocab(jd))
