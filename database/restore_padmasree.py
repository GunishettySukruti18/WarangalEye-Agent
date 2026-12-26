
import sqlite3
import json
import hashlib
from datetime import datetime

from database.db import get_connection

BACKUP_PATH = "database/warangaleye_backup.db"
HOSPITAL_ID = 5

def restore_padmasree():
    backup = sqlite3.connect(BACKUP_PATH)
    backup.row_factory = sqlite3.Row
    conn = get_connection()

    try:
        original = backup.execute(
            "SELECT hospital_data FROM hospitals WHERE id = ?",
            (HOSPITAL_ID,)
        ).fetchone()

        current = conn.execute(
            "SELECT hospital_data FROM hospitals WHERE id = ?",
            (HOSPITAL_ID,)
        ).fetchone()

        if not original or not current:
            raise ValueError("MediVision record not found.")

        original_data = json.loads(original["hospital_data"])
        current_data = json.loads(current["hospital_data"])

        padmasree = None

        for doctor in original_data.get("doctors", []):
            name = doctor.get("name", {}).get("value", "")
            if "Padmasree" in name:
                padmasree = doctor.copy()
                break

        if padmasree is None:
            raise ValueError("Padmasree not found in backup.")

        padmasree["name"]["value"] = "Dr. I. Padmasree"

        doctors = current_data.get("doctors", [])

        if not any(
            "Padmasree" in d.get("name", {}).get("value", "")
            for d in doctors
        ):
            doctors.append(padmasree)

        current_data["doctors"] = doctors

        hospital_json = json.dumps(
            current_data, ensure_ascii=False
        )

        content_hash = hashlib.sha256(
            hospital_json.encode("utf-8")
        ).hexdigest()

        current_time = datetime.now().astimezone().isoformat()

        conn.execute("BEGIN")
        conn.execute(
            """
            UPDATE hospitals
            SET hospital_data = ?,
                content_hash = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (hospital_json, content_hash, current_time, HOSPITAL_ID)
        )

        conn.commit()
        print("Padmasree recovery completed.")
        print("Total MediVision doctors:", len(doctors))

    except Exception:
        conn.rollback()
        raise

    finally:
        backup.close()
        conn.close()


if __name__ == "__main__":
    restore_padmasree()
