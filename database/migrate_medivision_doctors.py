"""Safely replace MediVision's unverified legacy doctor list.

Default mode is PREVIEW ONLY. Use --apply only after reviewing the preview.
Run from the WarangalEye-Agent project root:
    python -m database.migrate_medivision_doctors
    python -m database.migrate_medivision_doctors --apply
"""

import argparse
import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from config.settings import DATABASE_PATH
from database.db import calculate_content_hash, get_verified_branch_doctors
from schemas.doctor import Doctor, Evidence
from schemas.hospital import Hospital


HOSPITAL_ID = 5
EXPECTED_HOSPITAL_NAME = "MediVision Warangal"
SOURCE_URL = "https://www.medivisioneyecare.com/doctors/"
ASSOCIATION = "MediVision Warangal"
EXPECTED_OLD_DOCTOR_COUNT = 6


def evidence(value="Not available", confidence="low"):
    """Create source-backed evidence for the official directory."""
    if value == "Not available":
        return Evidence(value=value, source_url=None, confidence=confidence)
    return Evidence(value=value, source_url=SOURCE_URL, confidence=confidence)


def build_verified_roster():
    """Build only the three doctors individually marked Based at: Warangal."""
    entries = [
        {
            "name": "Dr. B. V. Mallikarjun",
            "specialization": "Cataract & Comprehensive Consultant",
        },
        {
            "name": "Dr. M. Mahesh",
            "specialization": "Cataract Consultant",
        },
        {
            "name": "Dr. D. Vaidehi",
            "specialization": "Consultant Ophthalmologist",
        },
    ]

    doctors = []
    for entry in entries:
        doctors.append(
            Doctor(
                name=evidence(entry["name"], "high"),
                specialization=evidence(entry["specialization"], "high"),
                experience=evidence(),
                consultation_timings=evidence(),
                hospital_association=evidence(ASSOCIATION, "high"),
                source_urls=[SOURCE_URL],
            )
        )
    return doctors


def load_target_record():
    if not DATABASE_PATH.exists():
        raise FileNotFoundError(f"Database not found: {DATABASE_PATH}")

    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    try:
        row = connection.execute(
            "SELECT id, hospital_name, hospital_data, content_hash "
            "FROM hospitals WHERE id = ?",
            (HOSPITAL_ID,),
        ).fetchone()
    finally:
        connection.close()

    if row is None:
        raise RuntimeError(f"Hospital ID {HOSPITAL_ID} was not found.")
    if row["hospital_name"].strip().lower() != EXPECTED_HOSPITAL_NAME.lower():
        raise RuntimeError(
            "Safety check failed: hospital ID 5 is "
            f"{row['hospital_name']!r}, not {EXPECTED_HOSPITAL_NAME!r}."
        )

    raw_data = json.loads(row["hospital_data"])
    hospital = Hospital.model_validate(raw_data)
    if len(hospital.doctors) != EXPECTED_OLD_DOCTOR_COUNT:
        raise RuntimeError(
            "Safety check failed: expected exactly "
            f"{EXPECTED_OLD_DOCTOR_COUNT} existing doctors, found "
            f"{len(hospital.doctors)}. No changes made."
        )

    return row, raw_data, hospital


def print_preview(old_doctors, new_doctors):
    print("\n========== MEDIVISION DOCTOR MIGRATION PREVIEW ==========")
    print(f"Database: {DATABASE_PATH}")
    print(f"Hospital ID: {HOSPITAL_ID} - {EXPECTED_HOSPITAL_NAME}")
    print(f"Existing doctors to archive: {len(old_doctors)}")
    for doctor in old_doctors:
        name = doctor.get("name", {}).get("value", "Not available")
        print(f"  - {name}")

    print(f"\nNew official Warangal roster: {len(new_doctors)}")
    for doctor in new_doctors:
        print(
            f"  - {doctor.name.value} | "
            f"{doctor.specialization.value} | "
            f"{doctor.hospital_association.value}"
        )
        print(f"    Source: {SOURCE_URL}")

    print("\nOther hospital fields, facilities, and source URLs: PRESERVED")
    print("Backup and JSON archive: created only when --apply is used")
    print("PREVIEW ONLY - database has NOT been modified.")


def create_database_backup(timestamp):
    backup_path = DATABASE_PATH.with_name(
        f"warangaleye_before_medivision_doctor_migration_{timestamp}.db"
    )
    source = sqlite3.connect(DATABASE_PATH)
    destination = sqlite3.connect(backup_path)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return backup_path


def apply_migration(original_row, original_raw_data, new_doctors):
    timestamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    backup_path = create_database_backup(timestamp)

    archive_path = DATABASE_PATH.parent / (
        f"medivision_doctors_archive_{timestamp}.json"
    )
    archive_payload = {
        "archived_at": datetime.now().astimezone().isoformat(),
        "hospital_id": HOSPITAL_ID,
        "hospital_name": EXPECTED_HOSPITAL_NAME,
        "source_note": "Previous stored roster archived before replacement; "
                       "records were not all explicitly marked Based at: Warangal.",
        "doctors": original_raw_data.get("doctors", []),
    }
    archive_path.write_text(
        json.dumps(archive_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    updated_data = dict(original_raw_data)
    updated_data["doctors"] = [doctor.model_dump(mode="json") for doctor in new_doctors]

    # Validate the exact roster with the project's current branch rules.
    validated_hospital = Hospital.model_validate(updated_data)
    verified = get_verified_branch_doctors(validated_hospital)
    if verified is None or len(verified) != 3:
        raise RuntimeError(
            "The project's strict branch-roster validator rejected the new list. "
            "Database was not changed; backup/archive files were retained."
        )

    new_json = validated_hospital.model_dump_json()
    new_hash = calculate_content_hash(validated_hospital.model_dump(mode="json"))
    updated_at = datetime.now().astimezone().isoformat()

    connection = sqlite3.connect(DATABASE_PATH)
    try:
        connection.execute("BEGIN IMMEDIATE")
        current = connection.execute(
            "SELECT hospital_name, hospital_data FROM hospitals WHERE id = ?",
            (HOSPITAL_ID,),
        ).fetchone()
        if current is None or current[0] != original_row["hospital_name"]:
            raise RuntimeError("Target record changed or disappeared; aborting.")
        if current[1] != original_row["hospital_data"]:
            raise RuntimeError(
                "Target record changed since preview; aborting to avoid overwriting newer data."
            )

        connection.execute(
            "UPDATE hospitals SET hospital_data = ?, content_hash = ?, updated_at = ? "
            "WHERE id = ?",
            (new_json, new_hash, updated_at, HOSPITAL_ID),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    check = sqlite3.connect(DATABASE_PATH)
    try:
        integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
        saved = check.execute(
            "SELECT hospital_data FROM hospitals WHERE id = ?", (HOSPITAL_ID,)
        ).fetchone()
        saved_data = json.loads(saved[0])
        saved_names = [d["name"]["value"] for d in saved_data["doctors"]]
    finally:
        check.close()

    if integrity != "ok" or len(saved_names) != 3:
        raise RuntimeError(
            f"Post-update verification failed: integrity={integrity}, "
            f"doctor_count={len(saved_names)}. Keep the backup for recovery."
        )

    print("\nMIGRATION APPLIED SUCCESSFULLY")
    print(f"Database backup: {backup_path}")
    print(f"Old doctor archive: {archive_path}")
    print(f"Verified doctors now stored: {len(saved_names)}")
    for name in saved_names:
        print(f"  - {name}")
    print(f"Database integrity: {integrity}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply the migration after creating a DB backup and JSON archive.",
    )
    args = parser.parse_args()

    row, raw_data, hospital = load_target_record()
    new_doctors = build_verified_roster()

    # Ensure the new roster passes validation before preview or apply.
    candidate = hospital.model_copy(deep=True)
    candidate.doctors = new_doctors
    verified = get_verified_branch_doctors(candidate)
    if verified is None or len(verified) != 3:
        raise RuntimeError(
            "Current database roster rules did not validate the three doctors. "
            "Check database/db.py before proceeding."
        )

    print_preview(raw_data.get("doctors", []), new_doctors)

    if args.apply:
        confirmation = input(
            "Type APPLY MEDIVISION DOCTORS to confirm this database update: "
        ).strip()
        if confirmation != "APPLY MEDIVISION DOCTORS":
            print("Confirmation did not match. No changes made.")
            return
        apply_migration(row, raw_data, new_doctors)


if __name__ == "__main__":
    main()
