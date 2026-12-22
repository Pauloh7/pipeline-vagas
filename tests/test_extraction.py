"""Cases taken from the gold sets in extraction/ (16/12/2026)."""
from extraction.schema import Requirements, Skill, name_parts, validate
from extraction.seniority import seniority_from_title


def test_name_parts():
    assert name_parts("Python, PyTorch, Hugging Face") == ["Python", "PyTorch", "Hugging Face"]
    assert name_parts("English (language)") == ["English"]
    assert name_parts("Embedded Systems Experience") == ["Embedded Systems"]
    assert name_parts("Looker, etc.") == ["Looker"]
    assert name_parts("Excel/Sheets") == ["Excel", "Sheets"]
    assert name_parts("GD&T") == ["GD&T"]
    assert name_parts("pre/post deployment measurement") == ["pre/post deployment measurement"]
    assert name_parts("CI/CD") == ["CI/CD"]
    assert name_parts("Excel/Sheets") == ["Excel", "Sheets"]
    assert name_parts("complex_web_application_platforms") == ["complex web application platforms"]


def _req(*skills, years=None, years_evidence=None):
    return Requirements(
        skills=[Skill(evidence=e, skill=s, category="tool", required=True) for s, e in skills],
        seniority="not_stated",
        years_evidence=years_evidence,
        min_years_experience=years,
        education="not_stated",
    )


TEXT = "Strong Python, PyTorch and Hugging Face. 5 to 7 years of experience. Must be 21 years of age."


def test_skill_with_evidence_missing_from_the_text_is_rejected():
    r = validate(_req(("Kubernetes", "Kubernetes experience")), TEXT)
    assert r["skills"] == []
    assert r["rejected_skills"][0]["reason"] == "no_evidence"


def test_name_missing_from_the_evidence_is_rejected():
    # paraphrase: the passage exists, but the name is not in it
    r = validate(_req(("Deep Learning Frameworks", "Strong Python, PyTorch and Hugging Face")), TEXT)
    assert r["skills"] == []


def test_list_becomes_items_with_evidence():
    r = validate(_req(("Python, PyTorch, Hugging Face", "Strong Python, PyTorch and Hugging Face")), TEXT)
    assert [s["skill"] for s in r["skills"]] == ["Python", "PyTorch", "Hugging Face"]


def test_degree_and_years_are_not_skills():
    r = validate(_req(("Bachelor's Degree", "Strong Python"), ("Years of Experience", "years of experience")), TEXT)
    assert r["skills"] == []


def test_years_need_the_number_in_the_evidence():
    assert validate(_req(years=5, years_evidence="5 to 7 years of experience"), TEXT)["min_years_experience"] == 5
    r = validate(_req(years=6, years_evidence="5 to 7 years of experience"), TEXT)
    assert r["min_years_experience"] is None and r["rejected_years_experience"] == 6


def test_seniority_from_the_title():
    assert seniority_from_title("(Senior) QA Test Engineer") == "senior"
    assert seniority_from_title("#6 Data Developer SSr (IoT)") == "mid"
    assert seniority_from_title("Mid-Market Sales Executive") == "not_stated"
    assert seniority_from_title("Account Manager") == "not_stated"
    assert seniority_from_title("Manager, Schedule and Cost Control") == "manager"
    assert seniority_from_title("Head of New Media") == "director"
    assert seniority_from_title("Breakout Airtable Automation Specialist") == "not_stated"


def test_acronyms_with_a_slash_do_not_split():
    assert name_parts("A/B testing") == ["A/B testing"]
    assert name_parts("CI/CD pipelines") == ["CI/CD pipelines"]
    assert name_parts("UI/UX design, Figma") == ["UI/UX design", "Figma"]
    assert name_parts("TCP/IP") == ["TCP/IP"]
