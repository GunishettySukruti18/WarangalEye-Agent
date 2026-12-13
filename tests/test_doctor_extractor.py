
from types import SimpleNamespace

import pytest
from google.genai.errors import ServerError
from tenacity import wait_none

from agents.extractor import (
    extract_doctors_for_hospital,
    generate_doctor_response,
)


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
    assert (
        doctors[0].qualification.value
        == "MBBS, MS (Ophthalmology)"
    )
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

    assert sharat.qualification.value == "Not available"
    assert sharat.specialization.value == "Not available"
    assert sharat.experience.value == "Not available"
