
"""
Safely update verified MediVision Warangal details.

Default: preview only.
Apply changes: python -m database.update_medivision_record --apply
"""

import argparse
import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from config.settings import DATABASE_PATH
from database.db import calculate_content_hash


HOSPITAL_ID = 5

OFFICIAL_URL = (
    "https://www.medivisioneyecare.com/eye-hospital-in-warangal/"
)

UPDATED_FIELDS = {
    "address": {
        "value": (
            "2, 80 Feet Road, Auto Nagar, Kothawada, "
            "Warangal – 506006, Telangana, India"
        ),
        "source_url": OFFICIAL_URL,
        "confidence": "high",
    },
    "contact_number": {
        "value": "040-4245 6666",
        "source_url": OFFICIAL_URL,
        "confidence": "high",
    },
    "working_hours": {
        "value": "Monday–Saturday, 9:00 AM–8:00 PM; Sunday closed",
        "source_url": OFFICIAL_URL,
        "confidence": "high",
    },
    "website": {
        "value": OFFICIAL_URL,
        "source_url": OFFICIAL_URL,
        "confidence": "high",
    },
}


def read_record(connection):
    row = connection.execute(
        """
        SELECT id, hospital_name, hospital_data, content_hash
        FROM hospitals
        WHERE id = ?
        """,
        (HOSPITAL_ID,),
    ).fetchone()

    if row is None:
        raise RuntimeError(
            f"Hospital ID {HOSPITAL_ID} was not found."
        )

    if row[1].strip().lower() != "medivision warangal":
        raise RuntimeError(
            f"Unexpected hospital at ID {HOSPITAL_ID}: {row[1]}"
        )

    return row


def create_backup():
    backup_path = DATABASE_PATH.with_name(
        "warangaleye_before_medivision_update_20261215.db"
    )

    if backup_path.exists():
        raise FileExistsError(
            f"Backup already exists: {backup_path}\n"
            "No file was overwritten. Choose a new backup filename "
            "after checking the existing backup."
        )

    source = sqlite3.connect(str(DATABASE_PATH))
    destination = sqlite3.connect(str(backup_path))

    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()

    # Verify that the backup can be opened and passes integrity check.
    check = sqlite3.connect(str(backup_path))

    try:
        result = check.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        if result != "ok":
            backup_path.unlink(missing_ok=True)
            raise RuntimeError(
                f"Backup integrity check failed: {result}"
            )
    finally:
        check.close()

    return backup_path


def preview(data):
    print("\n========== MEDIVISION UPDATE PREVIEW ==========")

    print(f"Hospital ID: {HOSPITAL_ID}")
    print(f"Hospital: {data.get('hospital_name', {}).get('value')}")

    print("\nFields to update:")

    for field, evidence in UPDATED_FIELDS.items():
        old_value = data.get(field, {}).get(
            "value", "Not available"
        )

        print(f"\n{field.upper()}")
        print(f"  OLD: {old_value}")
        print(f"  NEW: {evidence['value']}")

    print("\nInformation that will be preserved:")
    print(f"  Facilities: {len(data.get('facilities', []))}")
    print(f"  Doctors: {len(data.get('doctors', []))}")
    print("  Existing source URLs: preserved")

    print("\nPREVIEW ONLY: database has not been modified.")


def apply_update():
    connection = sqlite3.connect(str(DATABASE_PATH))

    try:
        connection.execute("BEGIN IMMEDIATE")

        row = read_record(connection)

        data = json.loads(row[2])

        # Update only the four verified fields.
        for field, evidence in UPDATED_FIELDS.items():
            data[field] = evidence.copy()

        # Preserve existing sources and add the official branch page.
        data["source_urls"] = sorted(
            set(data.get("source_urls", []))
            | {OFFICIAL_URL}
        )

        # Keep all other fields unchanged, including doctors,
        # facilities and retained evidence.
        updated_hash = calculate_content_hash(data)

        updated_json = json.dumps(
            data,
            ensure_ascii=False,
        )

        connection.execute(
            """
            UPDATE hospitals
            SET hospital_data = ?,
                content_hash = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                updated_json,
                updated_hash,
                datetime.now().astimezone().isoformat(),
                HOSPITAL_ID,
            ),
        )

        connection.commit()

        print("\nDatabase update committed.")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()

    # Verify the saved record after the transaction.
    verification = sqlite3.connect(str(DATABASE_PATH))

    try:
        row = verification.execute(
            """
            SELECT hospital_name, hospital_data, content_hash
            FROM hospitals
            WHERE id = ?
            """,
            (HOSPITAL_ID,),
        ).fetchone()

        if row is None:
            raise RuntimeError("Updated record could not be found.")

        saved_data = json.loads(row[1])

        if calculate_content_hash(saved_data) != row[2]:
            raise RuntimeError("Saved content hash does not match.")

        integrity = verification.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        if integrity != "ok":
            raise RuntimeError(
                f"Database integrity check failed: {integrity}"
            )

        print("\n========== VERIFICATION ==========")
        print(f"Hospital: {row[0]}")
        print(f"Facilities preserved: {len(saved_data.get('facilities', []))}")
        print(f"Doctors preserved: {len(saved_data.get('doctors', []))}")
        print(f"Address: {saved_data['address']['value']}")
        print(f"Contact: {saved_data['contact_number']['value']}")
        print(f"Working hours: {saved_data['working_hours']['value']}")
        print(f"Database integrity: {integrity}")
        print("Content hash: verified")

    finally:
        verification.close()


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply the MediVision update.",
    )

    args = parser.parse_args()

    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"Database not found: {DATABASE_PATH}"
        )

    connection = sqlite3.connect(str(DATABASE_PATH))

    try:
        row = read_record(connection)
        data = json.loads(row[2])
    finally:
        connection.close()

    preview(data)

    if not args.apply:
        return

    print("\nCreating database backup...")
    backup_path = create_backup()
    print(f"Backup created: {backup_path}")

    apply_update()


if __name__ == "__main__":
    main()
