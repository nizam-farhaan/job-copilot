from copilot.schemas import JDAnalysis
from copilot.services.checks import (
    check_bullet,
    new_numbers,
    numbers,
    resume_skill_violations,
)

JD = JDAnalysis(role="Backend", must_have=["Kafka", "Kubernetes", "Python"],
                nice_to_have=["Terraform"])


def test_numbers_extraction():
    assert numbers("Cut latency 30% for 4K users, 2.5x faster, $1,200 saved") == \
        {"30%", "4k", "2.5x", "1200"}
    assert numbers("Used S3 and EC2 with Python3") == set()


def test_new_number_fails():
    issues = check_bullet("Built order services", "Built order services handling 4K rps", JD)
    assert any("numbers" in i and "4k" in i for i in issues)


def test_same_numbers_pass():
    assert check_bullet("Migrated 12 services to Kubernetes",
                        "Moved 12 services onto Kubernetes", JD) == []


def test_changed_percentage_fails():
    assert new_numbers("reduced cost 20%", "reduced cost 25%") == {"25%"}


def test_new_tech_fails():
    issues = check_bullet("Built an event pipeline for order updates",
                          "Built a Kafka event pipeline for order updates", JD)
    assert any("kafka" in i for i in issues)


def test_alias_counts_as_same_tech():
    assert check_bullet("Deployed services on k8s", "Deployed services on Kubernetes", JD) == []


def test_tech_from_alias_map_without_jd():
    issues = check_bullet("Built dashboards", "Built dashboards on GCP", None)
    assert any("google cloud" in i for i in issues)


def test_length_fails():
    issues = check_bullet("Did things", "Did things " + "carefully " * 25, JD)
    assert any("too long" in i for i in issues)


def test_empty_fails():
    assert check_bullet("Did things", "   ", JD) == ["empty bullet"]


def test_plain_reword_passes():
    assert check_bullet("Wrote Python ETL jobs that reconciled bank statements",
                        "Developed Python ETL jobs reconciling bank statements", JD) == []


def test_resume_skill_violations():
    orig = "Python developer. Skills: Python, Docker"
    assert resume_skill_violations(orig, "Python and Docker expert", JD) == []
    assert resume_skill_violations(orig, "Python, Docker and Terraform", JD) == ["terraform"]
