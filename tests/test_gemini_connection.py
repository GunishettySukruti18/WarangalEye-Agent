
import importlib
from types import SimpleNamespace

import pytest
from google.genai.errors import ServerError
from tenacity import wait_none

from agents.extractor import generate_hospital_response
import config.settings as settings


class FakeModels:
    def __init__(self, failures):
        self.failures = failures
        self.calls = 0

    def generate_content(self, **kwargs):
        self.calls += 1

        if self.calls <= self.failures:
            raise ServerError(
                503,
                {"error": {"message": "Unavailable"}}
            )

        return SimpleNamespace(text="SUCCESS")


class FakeClient:
    def __init__(self, failures):
        self.models = FakeModels(failures)


class FailingModels:
    def __init__(self):
        self.calls = 0

    def generate_content(self, **kwargs):
        self.calls += 1
        raise RuntimeError("bad request")


def test_connection_test_retries_503_and_recovers():
    client = FakeClient(failures=2)

    generate_without_delay = generate_hospital_response.retry_with(
        wait=wait_none()
    )

    response = generate_without_delay(client, "Test prompt")

    assert response.text == "SUCCESS"
    assert client.models.calls == 3


def test_connection_test_does_not_retry_other_errors():
    client = FakeClient(failures=0)
    failing_models = FailingModels()
    client.models = failing_models

    generate_without_delay = generate_hospital_response.retry_with(
        wait=wait_none()
    )

    with pytest.raises(RuntimeError, match="bad request"):
        generate_without_delay(client, "Test prompt")

    assert failing_models.calls == 1


def test_empty_gemini_model_uses_configured_default(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "")

    reloaded_settings = importlib.reload(settings)

    assert reloaded_settings.GEMINI_MODEL == "gemini-3.5-flash-lite"
