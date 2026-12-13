"""
Tests for WarangalEye Agent source and hospital-association validation.
"""

from schemas.doctor import Doctor, Evidence
from schemas.hospital import Hospital
from agents.validator import (
    _approved_branch_urls,
    validate_hospital,
)


HOSPITAL_URL = "https://example.com/warangal-hospital"
BRANCH_URL = "https://www.maxivisioneyehospital.com/branches/warangal"
UNRELATED_URL = "https://www.lybrate.com/warangal/doctor/ophthalmologist"


def evidence(value="Not available", source_url=None):
    return Evidence(value=value, source_url=source_url)


def make_hospital(*, doctors=None, name="Sharat Maxivision, Warangal"):
    return Hospital(
        hospital_name=evidence(name, HOSPITAL_URL),
        address=evidence("Warangal, Telangana", HOSPITAL_URL),
        doctors=doctors or [],
        source_urls=[HOSPITAL_URL],
    )


def make_doctor(
    *,
    association="Sharat Maxivision, Warangal",
    association_source=BRANCH_URL,
    source_urls=None,
):
    return Doctor(
        name=evidence("Dr Test Ophthalmologist", BRANCH_URL),
        qualification=evidence("MBBS, MS", BRANCH_URL),
        specialization=evidence("Ophthalmology", BRANCH_URL),
        experience=evidence("10 years", BRANCH_URL),
        consultation_timings=evidence(),
        hospital_association=evidence(association, association_source),
        source_urls=source_urls or [BRANCH_URL],
    )


def test_hospital_without_doctors_is_valid_with_approved_hospital_sources():
    hospital = make_hospital()

    result = validate_hospital(hospital, [HOSPITAL_URL])

    assert result["valid"] is True
    assert result["errors"] == []


def test_doctor_with_official_warangal_branch_evidence_is_valid():
    hospital = make_hospital(doctors=[make_doctor()])

    result = validate_hospital(
        hospital,
        [HOSPITAL_URL],
        [BRANCH_URL],
    )

    assert result["valid"] is True
    assert result["errors"] == []


def test_unrelated_doctor_directory_is_rejected():
    doctor = make_doctor(
        association_source=UNRELATED_URL,
        source_urls=[UNRELATED_URL],
    )
    hospital = make_hospital(doctors=[doctor])

    result = validate_hospital(
        hospital,
        [HOSPITAL_URL],
        [UNRELATED_URL, BRANCH_URL],
    )

    assert result["valid"] is False
    assert any("Unapproved official branch source" in error for error in result["errors"])
    assert any("Unapproved doctor source" in error for error in result["errors"])


def test_doctor_associated_with_another_city_is_rejected():
    doctor = make_doctor(association="Sharat Maxivision, Hyderabad")
    hospital = make_hospital(doctors=[doctor])

    result = validate_hospital(
        hospital,
        [HOSPITAL_URL],
        [BRANCH_URL],
    )

    assert result["valid"] is False
    assert any("does not match the Warangal branch" in error for error in result["errors"])


def test_unconfirmed_doctor_association_is_rejected():
    doctor = make_doctor(association="Not available")
    hospital = make_hospital(doctors=[doctor])

    result = validate_hospital(
        hospital,
        [HOSPITAL_URL],
        [BRANCH_URL],
    )

    assert result["valid"] is False
    assert any("association is not confirmed" in error for error in result["errors"])


def test_partial_hospital_name_does_not_get_an_approved_branch_url():
    assert _approved_branch_urls("Sharat Maxivision Extra, Warangal") == set()


def test_known_hospital_alias_resolves_to_its_official_branch_url():
    assert _approved_branch_urls("Sharat Maxivision, Warangal") == {
        "https://www.maxivisioneyehospital.com/branches/warangal"
    }


def test_unapproved_hospital_evidence_url_is_rejected():
    hospital = make_hospital()
    hospital.address = evidence("Warangal", UNRELATED_URL)

    result = validate_hospital(hospital, [HOSPITAL_URL])

    assert result["valid"] is False
    assert any("Unapproved hospital source URL" in error for error in result["errors"])
