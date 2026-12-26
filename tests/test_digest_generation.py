import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from tools.generate_digest import generate_saved_digest


def test_digest_script_imports_when_started_from_tools_directory():
    tools_directory = Path(__file__).resolve().parents[1] / "tools"

    subprocess.run(
        [sys.executable, "-c", "import generate_digest"],
        cwd=tools_directory,
        check=True,
        capture_output=True,
        text=True,
    )


def test_saved_digest_generation_is_read_only_and_does_not_send_email(
    tmp_path,
):
    database_path = tmp_path / "saved.db"
    output_path = tmp_path / "review.html"
    hospital_data = {
        "hospital_name": {
            "value": "Example Eye Hospital",
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        }
    }
    connection = sqlite3.connect(database_path)
    try:
        connection.execute(
            """
            CREATE TABLE hospitals (
                hospital_name TEXT NOT NULL,
                hospital_data TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "INSERT INTO hospitals VALUES (?, ?)",
            (
                "Example Eye Hospital",
                json.dumps(hospital_data),
            ),
        )
        connection.commit()
    finally:
        connection.close()

    before = hashlib.sha256(database_path.read_bytes()).hexdigest()

    assert generate_saved_digest(database_path, output_path) == output_path

    digest = output_path.read_text(encoding="utf-8")
    after = hashlib.sha256(database_path.read_bytes()).hexdigest()
    assert before == after
    assert "Example Eye Hospital" in digest
    assert "No live research or email delivery was run." in digest
    assert "Change detection was not run." in digest
