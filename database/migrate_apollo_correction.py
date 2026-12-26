"""
Controlled Apollo Warangal record correction.
Default: preview only. Apply only with --apply and exact confirmation phrase.
"""

import argparse
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from config.settings import DATABASE_PATH
from database.db import calculate_content_hash

HOSPITAL_ID = 8
EXPECTED_OLD_NAME = "Apollo Hospitals"
NEW_NAME = "Apollo Reach N S R Hospital"
OFFICIAL_URL = "https://www.apollohospitals.com/hospitals/apollo-reach-n-s-r-hospital-warangal"
OLD_DIRECTORY_URL = "https://www.apollo247.com/doctors/ophthalmologists-in-warangal-scity"
NEW_ADDRESS = (
    "Kothapet X Road, Arepally, Warangal, Telangana 506006, India"
)
NEW_PHONE = "08062972811"
CONFIRMATION = "APPLY APOLLO WARANGAL CORRECTION"


def evidence(value, source_url, confidence="high"):
    return {
        "value": value,
        "source_url": source_url,
        "confidence": confidence,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply the correction after preview and confirmation.",
    )
    args = parser.parse_args()

    db_path = Path(DATABASE_PATH).resolve()
    if not db_path.exists():
        raise SystemExit(f"Database not found: {db_path}")

    connection = sqlite3.connect(db_path)
    try:
        row = connection.execute(
            "SELECT id, hospital_name, hospital_data, content_hash "
            "FROM hospitals WHERE id = ?",
            (HOSPITAL_ID,),
        ).fetchone()

        if row is None:
            raise SystemExit(f"Hospital ID {HOSPITAL_ID} not found.")

        record_id, stored_name, raw_data, old_hash = row
        if stored_name != EXPECTED_OLD_NAME:
            raise SystemExit(
                f"Safety stop: expected '{EXPECTED_OLD_NAME}', "
                f"found '{stored_name}'. No changes made."
            )

        data = json.loads(raw_data)
        current_doctors = data.get("doctors", [])

        print("\n========== APOLLO CORRECTION PREVIEW ==========")
        print(f"Database: {db_path}")
        print(f"Record ID: {record_id}")
        print(f"Current name: {stored_name}")
        print(f"New name: {NEW_NAME}")
        print(f"New address: {NEW_ADDRESS}")
        print(f"New contact: {NEW_PHONE}")
        print(f"Official website: {OFFICIAL_URL}")
        print(f"Doctors to archive and remove from branch roster: {len(current_doctors)}")
        for doctor in current_doctors:
            name = doctor.get("name", {}).get("value", "Unknown")
            print(f"  - {name}")
        print("Facilities: PRESERVED")
        print("Old citywide Apollo247 directory URL: retained in source history")
        print("Preview only; database has NOT been modified.")

        if not args.apply:
            print("\nTo apply later, run with --apply.")
            return

        typed = input(
            f"\nType exactly '{CONFIRMATION}' to continue: "
        ).strip()
        if typed != CONFIRMATION:
            print("Confirmation did not match. No changes made.")
            return

        timestamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
        backup_path = db_path.with_name(
            f"warangaleye_before_apollo_correction_{timestamp}.db"
        )
        archive_path = db_path.with_name(
            f"apollo_old_doctors_archive_{timestamp}.json"
        )

        # Create a consistent SQLite backup before changing anything.
        backup_connection = sqlite3.connect(backup_path)
        try:
            connection.backup(backup_connection)
        finally:
            backup_connection.close()

        archive_payload = {
            "hospital_id": record_id,
            "previous_hospital_name": stored_name,
            "archived_at": datetime.now().astimezone().isoformat(),
            "reason": (
                "The source was a citywide online-consultation directory, "
                "not evidence of association with the Apollo Reach NSR "
                "physical hospital branch in Warangal."
            ),
            "source_urls": data.get("source_urls", []),
            "doctors": current_doctors,
        }
        archive_path.write_text(
            json.dumps(archive_payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        # Correct only fields supported by the official branch page.
        data["hospital_name"] = evidence(NEW_NAME, OFFICIAL_URL, "high")
        data["address"] = evidence(NEW_ADDRESS, OFFICIAL_URL, "high")
        data["contact_number"] = evidence(NEW_PHONE, OFFICIAL_URL, "high")
        data["website"] = evidence(OFFICIAL_URL, OFFICIAL_URL, "high")

        # Do not claim the online directory doctors work at this branch.
        data["doctors"] = []

        # Keep both source references for traceability.
        sources = set(data.get("source_urls", []))
        sources.update({OFFICIAL_URL, OLD_DIRECTORY_URL})
        data["source_urls"] = sorted(sources)
        data["last_verified"] = datetime.now().astimezone().date().isoformat()

        new_hash = calculate_content_hash(data)
        new_json = json.dumps(data, ensure_ascii=False)

        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            UPDATE hospitals
            SET hospital_name = ?,
                hospital_data = ?,
                content_hash = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                NEW_NAME,
                new_json,
                new_hash,
                datetime.now().astimezone().isoformat(),
                record_id,
            ),
        )
        connection.commit()

        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        print("\nMIGRATION APPLIED SUCCESSFULLY")
        print(f"Backup: {backup_path}")
        print(f"Doctor archive: {archive_path}")
        print(f"Updated hospital: {NEW_NAME}")
        print("Doctors in branch roster: 0")
        print(f"Database integrity: {integrity}")

    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


if __name__ == "__main__":
    main()
