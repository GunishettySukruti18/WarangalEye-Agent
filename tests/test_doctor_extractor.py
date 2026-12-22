
from types import SimpleNamespace

import pytest
from google.genai.errors import ServerError
from tenacity import wait_none

from agents.extractor import (
    extract_doctors_for_hospital,
    enrich_doctor_details,
    generate_doctor_response,
)
from schemas.doctor import Doctor, Evidence


class FakeModels:
    def __init__(self, failures=0, error=None, response=None):
        self.failures = failures
        self.error = error
        self.response = response
        self.calls = 0

    def generate_content(self, **kwargs):
        self.calls += 1

        if self.calls <= self.failures:
            raise self.error

        return self.response


class FakeClient:
    def __init__(self, models):
        self.models = models


def test_official_sharat_branch_page_extracts_verified_doctor():
    doctors = extract_doctors_for_hospital(
        "Sharat Maxivision",
        [
            {
                "title": "Sharat Maxivision Eye Hospital, Warangal",
                "url": (
                    "https://www.maxivisioneyehospital.com/"
                    "branches/warangal"
                ),
                "content": (
                    "Sharat Maxivision Eye Hospital Warangal\n"
                    "Dr. C Sharat Babu\n"
                    "MBBS, MS (Ophthalmology)\n"
                    "30+ Years"
                ),
            }
        ],
    )

    assert len(doctors) == 1
    assert doctors[0].name.value == "Dr. C Sharat Babu"
    assert doctors[0].experience.value == "30+ Years"
    assert doctors[0].specialization.value == "Not available"
    assert (
        doctors[0].hospital_association.value
        == "Sharat Maxivision, Warangal"
    )


def test_doctor_response_retries_503_and_recovers():
    response = SimpleNamespace(text="SUCCESS")

    models = FakeModels(
        failures=2,
        error=ServerError(
            503,
            {"error": {"message": "Unavailable"}},
        ),
        response=response,
    )

    generate_without_delay = generate_doctor_response.retry_with(
        wait=wait_none()
    )

    result = generate_without_delay(
        FakeClient(models),
        "Test prompt",
    )

    assert result.text == "SUCCESS"
    assert models.calls == 3


def test_doctor_response_does_not_retry_other_errors():
    models = FakeModels(
        failures=1,
        error=RuntimeError("bad request"),
    )

    generate_without_delay = generate_doctor_response.retry_with(
        wait=wait_none()
    )

    with pytest.raises(RuntimeError, match="bad request"):
        generate_without_delay(
            FakeClient(models),
            "Test prompt",
        )

    assert models.calls == 1



def test_sharat_doctor_details_are_not_borrowed_from_another_doctor():
    doctors = extract_doctors_for_hospital(
        "Sharat Maxivision",
        [
            {
                "title": "Sharat Maxivision Eye Hospital, Warangal",
                "url": (
                    "https://www.maxivisioneyehospital.com/"
                    "branches/warangal"
                ),
                "content": (
                    "Sharat Maxivision Eye Hospital Warangal\n"
                    "Dr. C Sharat Babu\n"
                    "Dr. Ch Annapoorna\n"
                    "MBBS, DO, MS (Ophthalmology)\n"
                    "30+ Years\n"
                    "Sr. Refractive Surgeon"
                ),
            }
        ],
    )

    sharat = next(
        doctor for doctor in doctors
        if doctor.name.value == "Dr. C Sharat Babu"
    )

    assert sharat.specialization.value == "Not available"
    assert sharat.experience.value == "Not available"


def test_medivision_extracts_only_warangal_based_doctors():
    content = """
    Dr. B. V. Mallikarjun
    MS
    Cataract & Comprehensive Consultant
    Based at: Warangal

    Dr. M. Mahesh
    MS
    Cataract Consultant
    Based at: Warangal

    Dr. D. Vaidehi
    DO
    Consultant Ophthalmologist
    Based at: Warangal
    """

    doctors = extract_doctors_for_hospital(
        "MediVision Warangal",
        [{
            "title": "MediVision Official Doctors Directory",
            "url": "https://www.medivisioneyecare.com/doctors/",
            "content": content,
        }],
    )

    assert len(doctors) == 3

    expected = {
        "Dr. B. V. Mallikarjun": "Cataract & Comprehensive Consultant",
        "Dr. M. Mahesh": "Cataract Consultant",
        "Dr. D. Vaidehi": "Consultant Ophthalmologist",
    }

    for doctor in doctors:
        assert doctor.name.value in expected

        assert doctor.specialization.value == expected[doctor.name.value]
        assert doctor.hospital_association.value == "MediVision Warangal"
        assert doctor.source_urls == [
            "https://www.medivisioneyecare.com/doctors/"
        ]
        assert "qualification" not in doctor.model_dump(mode="json")


def test_medivision_rejects_doctor_without_warangal_base():
    content = """
    Dr. B. V. Mallikarjun
    MS
    Cataract & Comprehensive Consultant
    Based at: Warangal

    Dr. Other Consultant
    MS
    Retina Specialist
    Based at: Hyderabad
    """

    doctors = extract_doctors_for_hospital(
        "MediVision Warangal",
        [{
            "title": "MediVision Official Doctors Directory",
            "url": "https://www.medivisioneyecare.com/doctors/",
            "content": content,
        }],
    )

    names = [doctor.name.value for doctor in doctors]

    assert "Dr. B. V. Mallikarjun" in names
    assert "Dr. Other Consultant" not in names


def test_centre_for_sight_extracts_specialization_from_roster_section():
    doctors = extract_doctors_for_hospital(
        "Centre For Sight at Kakathiya Eye Hospital, Warangal",
        [{
            "title": "Eye Specialists in Warangal",
            "url": (
                "https://www.centreforsight.net/"
                "eye-hospitals-india/warangal"
            ),
            "content": (
                "Eye Care Specialists in Warangal\n"
                "Dr. Praveen P\n"
                "Specialisations\n"
                "Cataract Refractive\n"
                "Book An Appointment\n"
                "18+ Years Of Experience\n"
                "Dr. Neeraja\n"
                "Specialisations\n"
                "Retina\n"
                "Book An Appointment\n"
                "17+ Years Of Experience"
            ),
        }],
    )

    by_name = {doctor.name.value: doctor for doctor in doctors}
    assert by_name["Dr. Praveen P"].specialization.value == (
        "Cataract Refractive"
    )
    assert by_name["Dr. Neeraja"].specialization.value == "Retina"
    assert by_name["Dr. Neeraja"].experience.value == (
        "17+ Years Of Experience"
    )


def test_official_cfs_profile_enriches_only_matching_doctor():
    branch_url = (
        "https://www.centreforsight.net/"
        "eye-hospitals-india/warangal"
    )
    doctors = extract_doctors_for_hospital(
        "Centre For Sight at Kakathiya Eye Hospital, Warangal",
        [
            {
                "title": "Eye Specialists in Warangal",
                "url": branch_url,
                "content": (
                    "Dr. Praveen P 18+ Years Of Experience\n"
                    "Dr. Neeraja 17+ Years Of Experience"
                ),
            },
            {
                "title": "Dr. Praveen P",
                "url": "https://www.centreforsight.net/doctor/dr-praveen-p",
                "content": (
                    "Dr. Praveen P\n"
                    "18+ Years of Experience [ Warangal ]\n"
                    "Specializations\n"
                    "Cataract\n"
                    "Refractive"
                ),
            },
        ],
    )

    praveen = next(
        doctor for doctor in doctors
        if doctor.name.value == "Dr. Praveen P"
    )
    assert praveen.specialization.value != "Not available"
    assert praveen.hospital_association.source_url == branch_url
    assert "https://www.centreforsight.net/doctor/dr-praveen-p" in (
        praveen.source_urls
    )


def test_vasan_parser_requires_named_doctor_on_official_branch_page():
    doctors = extract_doctors_for_hospital(
        "Vasan Eye Care Hospital",
        [{
            "title": "Vasan Eye Hospital in Warangal",
            "url": "https://vasaneye.com/eye-hospital/warangal/",
            "content": (
                "Vasan Eye Care Warangal\n"
                "Dr. Rudhira Reddy\n"
                "Retina Specialist\n"
                "12+ Years Experience"
            ),
        }],
    )

    assert len(doctors) == 1
    assert doctors[0].name.value == "Dr. Rudhira Reddy"
    assert doctors[0].specialization.value == "Retina Specialist"
    assert doctors[0].experience.value == "12+ Years"


def test_doctor_enrichment_uses_matching_profile_section_only():
    branch_url = (
        "https://www.centreforsight.net/"
        "eye-hospitals-india/warangal"
    )
    profile_url = "https://www.centreforsight.net/doctor/dr-praveen-p"
    doctor = Doctor(
        name=Evidence(
            value="Dr. Praveen P",
            source_url=branch_url,
        ),
        hospital_association=Evidence(
            value="Centre For Sight, Warangal",
            source_url=branch_url,
        ),
        source_urls=[branch_url],
    )

    enriched = enrich_doctor_details(
        [doctor],
        [{
            "url": profile_url,
            "content": (
                "Dr. Praveen P\n"
                "Cataract and Refractive Surgeon\n"
                "18 years of experience\n"
                "Dr. Other Doctor\n"
                "Retina Specialist\n"
                "Doctor consultation timings: Monday 10 AM to 2 PM"
            ),
        }],
    )

    assert enriched[0].specialization.value == (
        "Cataract and Refractive Surgeon"
    )
    assert enriched[0].experience.value == "18 years of experience"
    assert enriched[0].consultation_timings.value == "Not available"
    assert enriched[0].specialization.source_url == profile_url
    assert enriched[0].hospital_association.source_url == branch_url
