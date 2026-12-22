import agents.sender as sender
import pytest


@pytest.fixture(autouse=True)
def clear_sent_email_keys(tmp_path, monkeypatch):
    with sender._send_lock:
        sender._sent_email_keys.clear()
    monkeypatch.setattr(
        sender,
        "LEDGER_PATH",
        tmp_path / "email_delivery_ledger.json",
    )


def test_send_email_returns_false_when_credentials_are_missing(monkeypatch):
    monkeypatch.setattr(sender, "GMAIL_SENDER", "")
    monkeypatch.setattr(sender, "GMAIL_APP_PASSWORD", "")
    monkeypatch.setattr(sender, "GMAIL_RECEIVER", "")

    try:
        sender.send_email("<html></html>")
    except ValueError as error:
        assert "Gmail credentials are missing" in str(error)
    else:
        raise AssertionError("Expected missing credentials to raise ValueError")


def configure_credentials(monkeypatch):
    monkeypatch.setattr(sender, "GMAIL_SENDER", "sender@example.com")
    monkeypatch.setattr(sender, "GMAIL_APP_PASSWORD", "secret")
    monkeypatch.setattr(sender, "GMAIL_RECEIVER", "receiver@example.com")


def test_send_email_does_not_expose_exception_text(monkeypatch, capsys):
    configure_credentials(monkeypatch)

    class FailingServer:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def login(self, *args):
            raise RuntimeError("secret SMTP detail")

        def send_message(self, message):
            pass

    monkeypatch.setattr(sender.smtplib, "SMTP_SSL", FailingServer)

    assert sender.send_email("<html></html>") is False
    output = capsys.readouterr().out
    assert "secret" not in output
    assert "RuntimeError" in output


def test_same_content_same_date_is_suppressed(monkeypatch):
    configure_credentials(monkeypatch)
    monkeypatch.setattr(sender, "local_send_date", lambda: "2026-12-16")
    sent = []
    assert not sender.LEDGER_PATH.exists()

    class SuccessfulServer:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def login(self, *args):
            pass

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr(sender.smtplib, "SMTP_SSL", SuccessfulServer)

    assert sender.send_email("<html>same</html>") is True
    assert sender.LEDGER_PATH.exists()
    with sender._send_lock:
        sender._sent_email_keys.clear()
    assert sender.send_email("<html>same</html>") is True
    assert len(sent) == 1


def test_same_content_next_date_is_sent(monkeypatch):
    configure_credentials(monkeypatch)
    dates = iter(["2026-12-16", "2026-12-17"])
    monkeypatch.setattr(sender, "local_send_date", lambda: next(dates))
    sent = []

    class SuccessfulServer:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def login(self, *args):
            pass

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr(sender.smtplib, "SMTP_SSL", SuccessfulServer)

    assert sender.send_email("<html>same</html>") is True
    assert sender.send_email("<html>same</html>") is True
    assert len(sent) == 2


def test_different_content_same_date_is_sent_to_preserve_updates(monkeypatch):
    """A distinct same-day digest is sent so updates are not hidden."""

    configure_credentials(monkeypatch)
    monkeypatch.setattr(sender, "local_send_date", lambda: "2026-12-16")
    sent = []

    class SuccessfulServer:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def login(self, *args):
            pass

        def send_message(self, message):
            sent.append(message)

    monkeypatch.setattr(sender.smtplib, "SMTP_SSL", SuccessfulServer)

    assert sender.send_email("<html>first</html>") is True
    assert sender.send_email("<html>updated</html>") is True
    assert len(sent) == 2


def test_failed_email_is_not_recorded_and_retry_is_permitted(monkeypatch):
    configure_credentials(monkeypatch)
    monkeypatch.setattr(sender, "local_send_date", lambda: "2026-12-16")
    attempts = []

    class FirstFailureThenSuccess:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def login(self, *args):
            pass

        def send_message(self, message):
            attempts.append(message)
            if len(attempts) == 1:
                raise RuntimeError("temporary failure")

    monkeypatch.setattr(
        sender.smtplib,
        "SMTP_SSL",
        FirstFailureThenSuccess,
    )

    assert sender.send_email("<html>retry</html>") is False
    assert sender.send_email("<html>retry</html>") is True
    assert len(attempts) == 2
