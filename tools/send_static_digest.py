from pathlib import Path
from agents.sender import send_email

project_root = Path(__file__).resolve().parents[1]
digest_path = project_root / "email_only_digest.html"
html_content = digest_path.read_text(encoding="utf-8")
if not html_content.strip():
    raise SystemExit("The email-only digest is empty.")
if not send_email(html_content):
    raise SystemExit("Email delivery failed.")
