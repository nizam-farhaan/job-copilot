import pytest

from copilot.latex.parser import parse_native
from copilot.schemas import JDAnalysis
from copilot.services.scoring import match_score, normalize, resume_text


def jd(must=(), nice=()):
    return JDAnalysis(role="Engineer", must_have=list(must), nice_to_have=list(nice))


def test_weights_two_to_one():
    score, matched, missing = match_score(jd(["python", "kafka"], ["docker", "rust"]),
                                          "python docker")
    # (2*1 + 1) / (2*2 + 2) = 3/6
    assert score == 50.0
    assert matched == ["python", "docker"] and missing == ["kafka", "rust"]


def test_all_and_none():
    assert match_score(jd(["go"], ["sql"]), "go and sql")[0] == 100.0
    assert match_score(jd(["go"], ["sql"]), "nothing")[0] == 0.0


def test_empty_jd_scores_zero():
    assert match_score(jd(), "python") == (0.0, [], [])


def test_rounding():
    score, _, _ = match_score(jd(["a1", "b1", "c1"]), "a1")
    assert score == 33.3


@pytest.mark.parametrize("skill,text,hit", [
    ("C++", "wrote c++ services", True),
    ("C++", "wrote c services", False),
    ("C", "wrote c++ services", False),
    ("C#", "built c# apis", True),
    ("Node.js", "used node.js daily", True),
    ("Node.js", "used nodejs daily", True),
    ("Java", "javascript only", False),
    ("Go", "go, rust", True),
    ("Go", "good at golang", True),
    ("R", "r and python", True),
    ("SQL", "postgresql", False),
    ("Kubernetes", "deployed on k8s", True),
    ("k8s", "kubernetes clusters", True),
    ("GCP", "google cloud platform", True),
    ("ML", "machine learning models", True),
    ("JS", "javascript", True),
    (".NET", "built .net apps", True),
])
def test_skill_matching(skill, text, hit):
    score, _, _ = match_score(jd([skill]), text)
    assert (score == 100.0) is hit


def test_either_side_of_or_and_slash():
    assert match_score(jd(["AWS or GCP"]), "deployed on gcp")[0] == 100.0
    assert match_score(jd(["Java / Kotlin"]), "kotlin services")[0] == 100.0
    assert match_score(jd(["Java / Kotlin"]), "swift")[0] == 0.0


def test_duplicates_counted_once_and_must_wins():
    score, matched, missing = match_score(jd(["Python", "python"], ["python", "go"]), "python")
    assert matched == ["python"] and missing == ["go"]
    assert score == round(100 * 2 / 3, 1)


def test_normalize():
    assert normalize("  Kubernetes, ") == "kubernetes"
    assert normalize("K8s") == "kubernetes"
    assert normalize("Node.js") == "node.js"


def test_prominence_weights_by_position(jake_tex):
    from copilot.services.scoring import prominence_score, skill_prominence
    m = parse_native(jake_tex)
    assert skill_prominence("fastapi", m) == 1.0        # exp1_b1, first bullet
    assert skill_prominence("celery", m) == 0.4         # proj1_b4, fourth bullet
    assert skill_prominence("numpy", m) == 0.3          # skills section only
    assert skill_prominence("docker", m) == 0.8         # exp1_b2 (second bullet)
    assert skill_prominence("rust", m) == 0.0
    jd_ = jd(["fastapi", "rust"], ["numpy"])
    # (2*1.0 + 2*0 + 1*0.3) / 5
    assert prominence_score(jd_, m) == round(100 * 2.3 / 5, 1)


def test_prominence_rises_when_relevant_bullet_moves_up_and_ignores_hidden(jake_tex):
    from copilot.services.scoring import prominence_score
    m = parse_native(jake_tex)
    jd_ = jd(["celery"])
    before = prominence_score(jd_, m)
    e = m.entry("proj1")
    e.bullets = [e.bullets[3], *e.bullets[:3]]          # "Used Celery and Redis" to the top
    assert prominence_score(jd_, m) == 100.0 > before
    e.bullets[0].hidden = True
    assert prominence_score(jd_, m) == 0.0              # hidden doesn't count; not in skills list


def test_prominence_empty_jd(jake_tex):
    from copilot.services.scoring import prominence_score
    assert prominence_score(jd(), parse_native(jake_tex)) == 0.0


def test_resume_text_uses_visible_only(jake_tex):
    m = parse_native(jake_tex)
    m.bullet("proj1_b4").hidden = True          # "Used Celery and Redis ..."
    text = resume_text(m)
    assert "celery" not in text and "gitlytics" in text and "pandas" in text
    assert match_score(jd(["Celery"]), text)[0] == 0.0
