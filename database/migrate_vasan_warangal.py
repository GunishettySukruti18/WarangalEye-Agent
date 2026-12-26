"""
Careful migration for the Vasan Eye Care Warangal record.

Default: preview only.
Apply: python -m database.migrate_vasan_warangal --apply
"""

import argparse
import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from config.settings import DATABASE_PATH
from database.db import calculate_content_hash

HOSPITAL_ID = 12
EXPECTED_NAME = "Vasan Eye Care Hospital"
BRANCH_URL = "https://vasaneye.com/eye-hospital/warangal/"
DOCTOR_DIRECTORY_URL = "https://vasaneye.com/eye-doctors/telangana/warangal/"
CONFIRMATION = "APPLY VASAN WARANGAL CORRECTION"

# The current official branch page uses 6-1-35/6-1-36, while older
# institutional listings and the existing DB use 6-1-135/6-1-136.
# Therefore this migration intentionally preserves the existing address
# until the discrepancy is independently resolved.
DOCTORS = [
    "Dr. Rudhira Reddy",
    "Dr. Sardar MD Khan",
    "Dr. Udit Ajmani",
    "Dr. Kaluvala Raj Kumar",
    "Dr. P Venkatram Narsaiah",
    "Dr. Manoj Kumar Phulari",
]


def evidence(value, source_url=None, confidence="high"):
    return {
        "value": value,
        "source_url": source_url if value != "Not available" else None,
        "confidence": confidence if value != "Not available" else "low",
    }


def build_doctors():
    result = []
    for name in DOCTORS:
        result.append({
            "name": evidence(name, BRANCH_URL),
            "specialization": evidence("Not available"),
            "experience": evidence("Not available"),
            "consultation_timings": evidence("Not available"),
            "hospital_association": evidence("Vasan Eye Care Warangal", BRANCH_URL),
            "source_urls": [BRANCH_URL],
        })
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    db_path = Path(DATABASE_PATH)
    if not db_path.exists():
        raise SystemExit(f"Database not found: {db_path}")

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT id, hospital_name, hospital_data FROM hospitals WHERE id=?",
            (HOSPITAL_ID,),
        ).fetchone()

        if row is None:
            raise SystemExit(f"Hospital ID {HOSPITAL_ID} not found.")
        if row["hospital_name"] != EXPECTED_NAME:
            raise SystemExit(
                "Safety stop: unexpected hospital name for ID 12: "
                f"{row['hospital_name']!r}"
            )

        data = json.loads(row["hospital_data"])
        old_doctors = data.get("doctors", [])
        new_doctors = build_doctors()

        print("\n========== VASAN WARANGAL CORRECTION PREVIEW ==========")
        print(f"Database: {db_path}")
        print(f"Record ID: {HOSPITAL_ID}")
        print(f"Hospital: {row['hospital_name']}")
        print(f"Official branch page: {BRANCH_URL}")
        print(f"Official doctor directory: {DOCTOR_DIRECTORY_URL}")
        print(f"Existing doctors to archive: {len(old_doctors)}")
        print("New official branch-listed doctors:")
        for name in DOCTORS:
            print(f"  - {name}")
        print(f"New doctor count: {len(new_doctors)}")
        print(f"Address: PRESERVED (official page conflicts with older listings)")
        print("Contact: will be set to official Vasan helpline 1800 571 2222")
        print("Website: will be set to official Warangal branch page")
        print("Working hours and facilities: PRESERVED")
        print("Other hospital fields: PRESERVED")
        print("Preview only; database has NOT been modified.")

        if not args.apply:
            return

        typed = input(
            f"\nType exactly '{CONFIRMATION}' to continue: "
        ).strip()
        if typed != CONFIRMATION:
            print("Confirmation did not match. No changes made.")
            return

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = db_path.with_name(
            f"warangaleye_before_vasan_correction_{timestamp}.db"
        )
        archive_path = db_path.with_name(
            f"vasan_old_doctors_archive_{timestamp}.json"
        )

        # Create a consistent SQLite backup before changing anything.
        backup_conn = sqlite3.connect(backup_path)
        try:
            conn.backup(backup_conn)
        finally:
            backup_conn.close()

        archive_payload = {
            "hospital_id": HOSPITAL_ID,
            "hospital_name": row["hospital_name"],
            "archived_at": datetime.now().isoformat(timespec="seconds"),
            "reason": (
                "Previous 30-doctor roster lacked branch association and "
                "contained reused/malformed source data."
            ),
            "doctors": old_doctors,
        }
        with archive_path.open("w", encoding="utf-8") as f:
            json.dump(archive_payload, f, ensure_ascii=False, indent=2)

        updated = dict(data)
        updated["doctors"] = new_doctors
        updated["contact_number"] = evidence(
            "1800 571 2222", BRANCH_URL
        )
        updated["website"] = evidence(BRANCH_URL, BRANCH_URL)
        sources = list(updated.get("source_urls", []))
        for url in (BRANCH_URL, DOCTOR_DIRECTORY_URL):
            if url not in sources:
                sources.append(url)
        updated["source_urls"] = sources
        updated["last_verified"] = datetime.now().date().isoformat()

        serialized = json.dumps(
            updated, ensure_ascii=False, separators=(",", ":")
        )
        content_hash = calculate_content_hash(updated)

        conn.execute(
            """
            UPDATE hospitals
            SET hospital_data=?, content_hash=?, updated_at=?
            WHERE id=?
            """,
            (
                serialized,
                content_hash,
                datetime.now().isoformat(timespec="seconds"),
                HOSPITAL_ID,
            ),
        )
        conn.commit()

        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        print("\nMIGRATION APPLIED SUCCESSFULLY")
        print(f"Backup: {backup_path}")
        print(f"Doctor archive: {archive_path}")
        print(f"Verified branch-listed doctors now stored: {len(new_doctors)}")
        print(f"Database integrity: {integrity}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
