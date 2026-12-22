
"""
Email sender agent for WarangalEye Agent.
Sends the daily HTML digest through Gmail SMTP.
"""

import hashlib
import json
import os
import re
import smtplib
import tempfile
import threading
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

from config.settings import (
    GMAIL_SENDER,
    GMAIL_APP_PASSWORD,
    GMAIL_RECEIVER
)
from config.settings import DATABASE_PATH

_sent_email_keys: set[tuple[str, str]] = set()
_send_lock = threading.Lock()
LEDGER_PATH = DATABASE_PATH.parent / "email_delivery_ledger.json"


def local_send_date() -> str:
    """Return today's date in the project's required local timezone."""

    return datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()


def _load_sent_email_keys() -> set[tuple[str, str]]:
    if not LEDGER_PATH.exists():
        return set()

    try:
        payload = json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
        keys = payload["sent_keys"]
        loaded_keys = {
            (entry[0], entry[1])
            for entry in keys
            if (
                isinstance(entry, list)
                and len(entry) == 2
                and isinstance(entry[0], str)
                and isinstance(entry[1], str)
            )
        }
        if len(loaded_keys) != len(keys):
            raise ValueError("Invalid delivery ledger entry.")
        for sent_date, digest in loaded_keys:
            date.fromisoformat(sent_date)
            if not re.fullmatch(r"[a-f0-9]{64}", digest):
                raise ValueError("Invalid digest in delivery ledger.")
        return loaded_keys
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        raise RuntimeError(
            "Email delivery ledger is unreadable; refusing to send."
        ) from error


def _save_sent_email_keys(
    keys: set[tuple[str, str]],
    current_date: str,
) -> None:
    cutoff = date.fromisoformat(current_date) - timedelta(days=60)
    retained = sorted(
        (sent_date, digest)
        for sent_date, digest in keys
        if date.fromisoformat(sent_date) >= cutoff
    )

    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix=f".{LEDGER_PATH.name}.",
            suffix=".tmp",
            dir=LEDGER_PATH.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump({"sent_keys": retained}, temporary)
            temporary.write("\n")
            temporary.flush()
            os.fsync(temporary.fileno())

        os.replace(temporary_path, LEDGER_PATH)
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()


def send_email(html_content: str):
    """Send one copy of this exact digest per Asia/Kolkata calendar day.

    A changed digest is sent even if another, different digest was sent
    earlier that day, so newly discovered information is not suppressed.
    """

    if not all([
        GMAIL_SENDER,
        GMAIL_APP_PASSWORD,
        GMAIL_RECEIVER
    ]):
        raise ValueError(
            "Gmail credentials are missing from .env"
        )

    digest_hash = hashlib.sha256(
        html_content.encode("utf-8")
    ).hexdigest()
    duplicate_key = (local_send_date(), digest_hash)

    with _send_lock:
        _sent_email_keys.update(_load_sent_email_keys())
        if duplicate_key in _sent_email_keys:
            print("Duplicate email suppressed.")
            return True

        message = EmailMessage()
        message["Subject"] = "WarangalEye - Daily Eye Healthcare Digest"
        message["From"] = GMAIL_SENDER
        message["To"] = GMAIL_RECEIVER
        message.set_content(
            "Your email application does not support HTML. "
            "Please open this email in an HTML-compatible application."
        )
        message.add_alternative(html_content, subtype="html")

        try:
            with smtplib.SMTP_SSL(
                "smtp.gmail.com", 465, timeout=30
            ) as server:
                server.login(GMAIL_SENDER, GMAIL_APP_PASSWORD)
                server.send_message(message)
        except Exception as error:
            print(
                "Email sending failed "
                f"(SMTP error type: {type(error).__name__})."
            )
            return False

        _sent_email_keys.add(duplicate_key)
        try:
            _save_sent_email_keys(
                _sent_email_keys,
                current_date=duplicate_key[0],
            )
        except Exception as error:
            raise RuntimeError(
                "Email was accepted by SMTP, but its duplicate-prevention "
                "ledger could not be saved; verify delivery before retrying."
            ) from error

        print("Email sent successfully!")
        return True
