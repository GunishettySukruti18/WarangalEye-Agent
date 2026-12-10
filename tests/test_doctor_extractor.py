import json
from types import SimpleNamespace

import pytest
from google.genai.errors import ServerError
from tenacity import wait_none

from agents.extractor import (
    extract_doctors_for_hospital,
    generate_doctor_response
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


def test_doctor_extraction_retries_503_and_recovers(monkeypatch):
    response = SimpleNamespace(
        text=json.dumps({
            "doctors": [
                {
                    "name": "Dr. Example",
                    "qualification": "MBBS",
                    "specialization": "Ophthalmology",
                    "experience": "10 years",
                    "consultation_timings": "Weekdays"
                }
            ]
        })
    )
    models = FakeModels(
        failures=1,
        error=ServerError(503, {"error": {"message": "Unavailable"}}),
        response=response
    )
    client = FakeClient(models)
    generate_without_delay = generate_doctor_response.retry_with(
        wait=wait_none()
    )
    monkeypatch.setattr("agents.extractor.get_gemini_client", lambda: client)
    monkeypatch.setattr(
        "agents.extractor.generate_doctor_response",
        generate_without_delay
    )

    doctors = extract_doctors_for_hospital(
        "Centre For Sight, Warangal",
        [{"title": "Doctor listing", "url": "https://example.com", "content": "Doctor listing"}]
    )

    assert models.calls == 2
    assert len(doctors) == 1
    assert doctors[0].name.value == "Dr. Example"


def test_doctor_response_does_not_retry_other_errors():
    models = FakeModels(
        failures=1,
        error=RuntimeError("bad request")
    )
    generate_without_delay = generate_doctor_response.retry_with(
        wait=wait_none()
    )

    with pytest.raises(RuntimeError, match="bad request"):
        generate_without_delay(FakeClient(models), "prompt")

    assert models.calls == 1
