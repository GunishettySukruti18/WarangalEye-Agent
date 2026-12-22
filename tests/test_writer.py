
from agents.writer import format_evidence, format_link, generate_email_digest
from schemas.doctor import Doctor, Evidence
from schemas.hospital import Hospital
from database import db
import shutil


def test_successful_research_with_updates():
    html = generate_email_digest(
        hospitals=[],
        fresh_hospital_names=["Apollo Hospitals"],
        research_status="successful",
    )

    assert "New or updated hospital records were found." in html


def test_user_provided_experience_is_marked_without_false_source_link():
    experience = Evidence(
        value="6 years",
        source_note="User-provided; unverified",
        confidence="low",
    )

    formatted = format_evidence(experience)

    assert formatted == "6 years <span>(User-provided; unverified)</span>"
    assert "View source" not in formatted


def test_digest_hides_user_provided_experience_note():
    source = "https://example.com/doctor"
    doctor = Doctor(
        name=Evidence(value="Dr Example", source_url=source),
        specialization=Evidence(value="Ophthalmologist", source_url=source),
        experience=Evidence(
            value="5+ years",
            source_note="User-provided; unverified",
            confidence="low",
        ),
        consultation_timings=None,
        hospital_association=Evidence(value="Example Eye Hospital", source_url=source),
        source_urls=[source],
    )
    hospital = Hospital(
        hospital_name=Evidence(value="Example Eye Hospital", source_url=source),
        doctors=[doctor],
    )

    html = generate_email_digest([hospital])

    assert "5+ years" in html
    assert "User-provided; unverified" not in html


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
    assert "Previously saved database records are not included." in html


def test_failed_research_does_not_render_saved_hospital():
    hospital = Hospital(
        hospital_name=Evidence(
            value="Saved Only Eye Hospital",
            source_url="https://example.com/hospital",
        )
    )

    html = generate_email_digest(
        hospitals=[hospital],
        research_status="failed",
    )

    assert "Saved Only Eye Hospital" not in html
    assert "No hospital records available." in html


def test_partial_research():
    html = generate_email_digest(
        hospitals=[],
        fresh_hospital_names=[],
        research_status="partial",
    )

    assert "Today's research was partially completed." in html
    assert "Some searches failed." in html
    assert "may not contain all available hospital information." in html


def test_digest_displays_retained_fields_and_escapes_html():
    doctor = Doctor(
        name=Evidence(
            value="<Dr Script>",
            source_url="https://example.com/doctor",
            confidence="high",
        ),
        specialization=Evidence(
            value="Retina & Cornea",
            source_url="https://example.com/doctor",
            confidence="high",
        ),
        experience=Evidence(
            value="10 years",
            source_url="https://example.com/doctor",
            confidence="high",
        ),
        consultation_timings=Evidence(
            value="Weekdays",
            source_url="https://example.com/doctor",
            confidence="high",
        ),
        hospital_association=Evidence(
            value="Example Eye Hospital",
            source_url="https://example.com/doctor",
            confidence="high",
        ),
        source_urls=["https://example.com/doctor"],
    )

    hospital = Hospital(
        hospital_name=Evidence(
            value="Example <Eye> Hospital",
            source_url="https://example.com/hospital",
            confidence="high",
        ),
        website=Evidence(
            value="https://example.com",
            source_url="https://example.com/hospital",
            confidence="high",
        ),
        working_hours=Evidence(
            value="Weekdays <9-5>",
            source_url="https://example.com/hospital",
            confidence="high",
        ),
        address=Evidence(
            value="Warangal & Hanamkonda",
            source_url="https://example.com/hospital",
            confidence="high",
        ),
        contact_number=Evidence(
            value="9876543210",
            source_url="https://example.com/hospital",
            confidence="high",
        ),
        facilities=[
            Evidence(
                value="Diagnostic services",
                source_url="https://example.com/hospital",
                confidence="high",
            )
        ],
        doctors=[doctor],
    )

    html = generate_email_digest([hospital])

    assert "Example &lt;Eye&gt; Hospital" in html
    assert "Warangal &amp; Hanamkonda" in html
    assert "Weekdays &lt;9-5&gt;" in html
    assert "9876543210" in html
    assert 'href="https://example.com"' in html
    assert "Diagnostic services" in html
    assert "Retina &amp; Cornea" in html
    assert "<strong>Specialization:</strong>" in html
    assert "<strong>Experience:</strong>" in html
    assert "10 years" in html
    assert "Example Eye Hospital" not in html
    assert "Hospital Association" not in html
    assert "Visit website" in html
    assert "&lt;Dr Script&gt;" in html
    assert '<meta name="viewport"' in html
    assert "Consultation Timings" not in html
    assert html.count(">View source</a>") == 2
    assert 'href="https://example.com/doctor"' not in html

    removed_labels = (
        "Google Maps:",
        "Appointment Booking:",
        "Rating:",
        "Ratings and Reviews:",
        "Emergency Services:",
        "Qualification:",
        "Consultation Fee:",
        "<p>Booking:",
    )
    assert all(label not in html for label in removed_labels)


def test_digest_omits_consultation_timings_when_not_requested():
    source = "https://example.com/doctor"
    doctor = Doctor(
        name=Evidence(value="Dr Example", source_url=source),
        specialization=Evidence(value="Ophthalmologist", source_url=source),
        experience=Evidence(value="Not available"),
        consultation_timings=None,
        hospital_association=Evidence(
            value="Example Eye Hospital",
            source_url=source,
        ),
        source_urls=[source],
    )
    hospital = Hospital(
        hospital_name=Evidence(
            value="Example Eye Hospital",
            source_url=source,
        ),
        doctors=[doctor],
    )

    html = generate_email_digest([hospital])
    doctor_section = html.split('<div class="doctor">', 1)[1].split(
        "</div>", 1
    )[0]

    assert "Consultation Timings" not in doctor_section


def test_official_website_link_uses_destination_and_keeps_citation():
    website = Evidence(
        value="https://hospital.example/warangal",
        source_url="https://hospital.example/about",
        confidence="high",
    )

    website_html = format_link(website, "Visit official website")

    assert 'href="https://hospital.example/warangal"' in website_html
    assert 'href="https://hospital.example/about"' in website_html
    assert "View source" in website_html


def test_invalid_or_missing_website_link_destinations_are_safe_text():
    invalid = Evidence(
        value='javascript:alert("x")',
        source_url="https://hospital.example/source",
        confidence="low",
    )

    assert "<a " not in format_link(invalid)
    assert "javascript:alert(&quot;x&quot;)" in format_link(invalid)
    assert format_link(Evidence()) == "Not available"
    invalid_port = Evidence(
        value="https://hospital.example:99999/reserve",
        source_url="https://hospital.example/source",
        confidence="low",
    )
    assert "<a " not in format_link(invalid_port)


def test_digest_handles_empty_hospital_and_doctor_lists():
    html = generate_email_digest([])

    assert "No hospital records available." in html
    assert "No changes detected." in html


def test_digest_can_render_read_only_copy_of_actual_database(tmp_path, monkeypatch):
    source_db = db.DATABASE_PATH
    copied_db = tmp_path / "warangaleye.db"
    shutil.copy2(source_db, copied_db)
    monkeypatch.setattr(db, "DATABASE_PATH", copied_db)

    records = db.get_all_hospitals()
    hospitals = [
        Hospital.model_validate(record["hospital_data"])
        for record in records
    ]

    html = generate_email_digest(hospitals)

    assert "<!DOCTYPE html>" in html
    assert hospitals
