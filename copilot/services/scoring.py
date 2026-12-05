"""Deterministic match score: no LLM, so the number is repeatable.

score = 100 * (2*must_matched + nice_matched) / (2*must_total + nice_total)
"""
from __future__ import annotations

import re

from copilot.schemas import JDAnalysis, ResumeModel

# alias -> canonical (extend freely)
ALIASES: dict[str, str] = {
    "k8s": "kubernetes",
    "js": "javascript",
    "ts": "typescript",
    "gcp": "google cloud",
    "google cloud platform": "google cloud",
    "ml": "machine learning",
    "ai": "artificial intelligence",
    "nlp": "natural language processing",
    "postgres": "postgresql",
    "golang": "go",
    "nodejs": "node.js",
    "reactjs": "react",
    "react.js": "react",
    "aws": "amazon web services",
    "sklearn": "scikit-learn",
    "powerbi": "power bi",
    "ms excel": "excel",
    "microsoft excel": "excel",
}

_PUNCT_EDGE = re.compile(r"^[\s\"'`,;:()\[\]{}!?*]+|[\s\"'`,;:()\[\]{}!?*.]+$")


def normalize(skill: str) -> str:
    s = skill.lower().strip()
    s = _PUNCT_EDGE.sub("", s)
    s = re.sub(r"\s+", " ", s)
    return ALIASES.get(s, s)


def _term_regex(term: str) -> re.Pattern:
    return re.compile(r"(?<![\w+#])" + re.escape(term) + r"(?![\w+#])")


def _alternatives(skill: str) -> list[str]:
    """'A or B' / 'A / B' -> [A, B] (plus the whole phrase)."""
    s = normalize(skill)
    parts = [normalize(p) for p in re.split(r"\s+or\s+|\s*/\s*", s) if p.strip()]
    alts = [s] + [p for p in parts if p and p != s]
    return list(dict.fromkeys(alts))


def augment_text(text: str) -> str:
    """Lowercase resume text plus the canonical name of every alias found in it."""
    low = text.lower()
    extra = [canon for alias, canon in ALIASES.items() if _term_regex(alias).search(low)]
    return low + ("\n" + "\n".join(extra) if extra else "")


def contains_skill(text_aug: str, skill: str) -> bool:
    """`text_aug` must come from augment_text()."""
    for alt in _alternatives(skill):
        if _term_regex(alt).search(text_aug):
            return True
        # reverse alias: JD says "kubernetes", text has an alias spelled out
        for alias, canon in ALIASES.items():
            if canon == alt and _term_regex(alias).search(text_aug):
                return True
    return False


def resume_text(model: ResumeModel) -> str:
    """Visible bullets + skills + project tech + entry headings, plain, lowercased."""
    return model.visible_text().lower()


def match_score(jd: JDAnalysis, text: str) -> tuple[float, list[str], list[str]]:
    must = list(dict.fromkeys(normalize(s) for s in jd.must_have if s.strip()))
    nice = [s for s in dict.fromkeys(normalize(s) for s in jd.nice_to_have if s.strip())
            if s not in must]
    if not must and not nice:
        return 0.0, [], []
    aug = augment_text(text)
    matched, missing = [], []
    must_hit = nice_hit = 0
    for s in must:
        if contains_skill(aug, s):
            must_hit += 1
            matched.append(s)
        else:
            missing.append(s)
    for s in nice:
        if contains_skill(aug, s):
            nice_hit += 1
            matched.append(s)
        else:
            missing.append(s)
    score = 100 * (2 * must_hit + nice_hit) / (2 * len(must) + len(nice))
    return round(score, 1), matched, missing
