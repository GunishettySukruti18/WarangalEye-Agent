
"""
Email sender agent for WarangalEye Agent.
Sends the daily HTML digest through Gmail SMTP.
"""

import smtplib
from email.message import EmailMessage

from config.settings import (
    GMAIL_SENDER,
    GMAIL_APP_PASSWORD,
    GMAIL_RECEIVER
)


def send_email(html_content: str):
    """Send the HTML digest using Gmail SMTP."""

    if not all([
        GMAIL_SENDER,
        GMAIL_APP_PASSWORD,
        GMAIL_RECEIVER
    ]):
        raise ValueError(
            "Gmail credentials are missing from .env"
        )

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

            server.login(
                GMAIL_SENDER,
                GMAIL_APP_PASSWORD
            )

            server.send_message(message)

        print("Email sent successfully!")

        return True

    except Exception as error:
        print(f"Email sending failed: {error}")
        return False
