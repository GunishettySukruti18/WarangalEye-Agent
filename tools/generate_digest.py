"""Generate a review digest from the saved database without running the workflow."""

import json
import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from agents.writer import generate_email_digest
from config.settings import DATABASE_PATH
from schemas.hospital import Hospital


OUTPUT_PATH = PROJECT_ROOT / "daily_digest.html"


def generate_saved_digest(
    database_path: Path = DATABASE_PATH,
    output_path: Path = OUTPUT_PATH,
) -> Path:
    """Read the database in SQLite read-only mode and write the HTML digest."""

    database_path = Path(database_path).resolve(strict=True)
    output_path = Path(output_path).resolve()
    connection = sqlite3.connect(
        database_path.as_uri() + "?mode=ro",
        uri=True,
    )
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            """
            SELECT hospital_data
            FROM hospitals
            ORDER BY hospital_name COLLATE NOCASE
            """
        ).fetchall()
        hospitals = [
            Hospital.model_validate(json.loads(row["hospital_data"]))
            for row in rows
        ]
    finally:
        connection.close()

    output_path.write_text(
        generate_email_digest(hospitals, research_status="snapshot"),
        encoding="utf-8",
    )
    return output_path


if __name__ == "__main__":
    print(generate_saved_digest())
