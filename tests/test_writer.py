
from agents.writer import generate_email_digest


def test_successful_research_with_updates():
    html = generate_email_digest(
        hospitals=[],
        fresh_hospital_names=["Apollo Hospitals"],
        research_status="successful",
    )

    assert "New or updated hospital records were found." in html


def test_successful_research_without_changes():
    html = generate_email_digest(
        hospitals=[],
        fresh_hospital_names=[],
        research_status="successful",
    )

    assert "No changes were detected in the hospital records." in html


def test_failed_research():
    html = generate_email_digest(
        hospitals=[],
        fresh_hospital_names=[],
        research_status="failed",
    )

    assert "could not be completed successfully." in html
    assert "previously saved information." in html


def test_partial_research():
    html = generate_email_digest(
        hospitals=[],
        fresh_hospital_names=[],
        research_status="partial",
    )

    assert "Today's research was partially completed." in html
    assert "Some searches failed." in html
    assert "may not contain all available hospital information." in html
