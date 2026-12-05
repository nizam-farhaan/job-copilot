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


# ------------------------------------------------------------------ display names for gap skills
_PRETTY = {
    "postgresql": "PostgreSQL", "mysql": "MySQL", "javascript": "JavaScript",
    "typescript": "TypeScript", "node.js": "Node.js", "fastapi": "FastAPI", "graphql": "GraphQL",
    "github": "GitHub", "gitlab": "GitLab", "bigquery": "BigQuery", "mongodb": "MongoDB",
    "pytorch": "PyTorch", "tensorflow": "TensorFlow", "scikit-learn": "scikit-learn",
    "pandas": "pandas", "numpy": "NumPy", "matplotlib": "Matplotlib", "power bi": "Power BI",
    "grpc": "gRPC", "kubernetes": "Kubernetes", "amazon web services": "AWS",
    "google cloud": "Google Cloud", "ci/cd": "CI/CD", "rest api design": "REST API design",
    "a/b testing": "A/B testing", "c++": "C++", "c#": "C#", ".net": ".NET",
}
_UPPER = {"sql", "aws", "gcp", "api", "apis", "css", "html", "etl", "ml", "ai", "nlp", "llm",
          "rest", "upi", "fmcg", "sas", "spss", "dbt", "jvm", "ios", "sre", "erp", "crm"}


def display_skill(skill: str) -> str:
    s = normalize(skill)
    if s in _PRETTY:
        return _PRETTY[s]
    words = []
    for w in s.split():
        words.append(w.upper() if w in _UPPER else (_PRETTY.get(w) or (w[:1].upper() + w[1:])))
    return " ".join(words)


def gap_options(missing: list[str]) -> list[str]:
    """Missing JD skills as tickable options: 'A or B' / 'A / B' become separate options."""
    out: list[str] = []
    for m in missing:
        for alt in _alternatives(m)[1:] or [normalize(m)]:
            if alt and alt not in out:
                out.append(alt)
    return out


# ------------------------------------------------------------------ prominence (option C)
# Where a skill shows up decides how visible it is to a recruiter skimming the page.
BULLET_POS_WEIGHTS = (1.0, 0.8, 0.6)     # 1st, 2nd, 3rd visible bullet of an entry
BULLET_LATER = 0.4
TECH_LIST = 0.6                           # project tech line
SKILLS_ONLY = 0.3                         # only in the Technical Skills section


def _jd_skills(jd: JDAnalysis) -> list[tuple[str, int]]:
    must = list(dict.fromkeys(normalize(s) for s in jd.must_have if s.strip()))
    nice = [s for s in dict.fromkeys(normalize(s) for s in jd.nice_to_have if s.strip())
            if s not in must]
    return [(s, 2) for s in must] + [(s, 1) for s in nice]


def skill_prominence(skill: str, model: ResumeModel) -> float:
    best = 0.0
    for e in model.entries:
        visible = [b for b in e.bullets if not b.hidden]
        for i, b in enumerate(visible):
            if contains_skill(augment_text(b.text), skill):
                w = BULLET_POS_WEIGHTS[i] if i < len(BULLET_POS_WEIGHTS) else BULLET_LATER
                best = max(best, w)
        if best < TECH_LIST and e.tech and contains_skill(augment_text(", ".join(e.tech)), skill):
            best = max(best, TECH_LIST)
        if best >= 1.0:
            return 1.0
    if best < SKILLS_ONLY:
        skills_text = "\n".join(", ".join(s.items) for s in model.skills)
        if contains_skill(augment_text(skills_text), skill):
            best = SKILLS_ONLY
    return best


def prominence_score(jd: JDAnalysis, model: ResumeModel) -> float:
    """0-100: how prominently the resume shows the job's skills (weighted 2:1 must/nice).

    Rewording a bullet to use the job's exact term for something it already shows, or
    moving relevant bullets to the top of their entry, raises it. Adding a skill the
    resume doesn't have is impossible (fact checks), so it can't be gamed that way.
    """
    skills = _jd_skills(jd)
    if not skills:
        return 0.0
    total = sum(w for _, w in skills)
    got = sum(w * skill_prominence(s, model) for s, w in skills)
    return round(100 * got / total, 1)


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
