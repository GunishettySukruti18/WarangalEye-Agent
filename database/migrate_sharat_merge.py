
import argparse
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from config.settings import DATABASE_PATH
from database.db import (
    ROSTER_RULES,
    calculate_content_hash,
    get_verified_branch_doctors,
    is_official_branch_url,
)
from schemas.hospital import Hospital
from schemas.doctor import Doctor, Evidence


KEEPER_ID = 1
DUPLICATE_ID = 14
EXPECTED_BEFORE = 13
EXPECTED_AFTER = 12

HOSPITAL_NAME = "Sharat Maxivision Super Speciality Eye Hospitals"
SECONDARY_NAME = "Maxivision Eye Hospital"

BRANCH_URL = "https://www.maxivisioneyehospital.com/branches/warangal"
CONTACT_NUMBER = "+91 9240 214 612"

BASE_DIR = Path(DATABASE_PATH).resolve().parent
BACKUP_PATH = BASE_DIR / "warangaleye_before_sharat_merge.db"
ARCHIVE_PATH = BASE_DIR / "unverified_maxivision_doctors_review.json"

ROSTER_RULE = ROSTER_RULES[HOSPITAL_NAME.lower()]

EXPECTED_DOCTORS = {
    "Dr. C Sharat Babu",
    "Dr. Ch Annapoorna",
    "Dr. Srujana",
    "Dr. I.S.Murthy",
    "Dr. Naeem Hussain",
    "Dr. Chilukuri Sanjana",
}


def normalize_evidence(raw):
    if not isinstance(raw, dict):
        return Evidence()

    value = raw.get("value", "Not available")

    if value == "Not available":
        return Evidence()

    return Evidence(
        value=value,
        source_url=raw.get("source_url"),
        confidence=raw.get("confidence", "low"),
    )


def normalize_branch_doctor(raw):
    sources = raw.get("source_urls", [])

    if not sources or not all(
        is_official_branch_url(url, ROSTER_RULE)
        for url in sources
    ):
        return None

    name = normalize_evidence(raw.get("name"))

    if name.value == "Not available":
        return None

    association = Evidence(
        value=ROSTER_RULE["association"],
        source_url=BRANCH_URL,
        confidence="high",
    )

    return Doctor(
        name=name,
        # Legacy extraction placed experience in specialization.
        specialization=Evidence(),
        experience=normalize_evidence(
            raw.get("experience")
        ),
        consultation_timings=normalize_evidence(
            raw.get("consultation_timings")
        ),
        hospital_association=association,
        source_urls=sources,
    )


def connect_readonly(path):
    return sqlite3.connect(
        f"{path.resolve().as_uri()}?mode=ro",
        uri=True,
    )


def read_all_records(connection):
    return connection.execute(
        """
        SELECT id, hospital_name, hospital_data,
               content_hash, created_at, updated_at
        FROM hospitals
        ORDER BY id
        """
    ).fetchall()


def verify_backup(live_records):
    if not BACKUP_PATH.is_file():
        raise RuntimeError("Verified database backup is missing.")

    backup = connect_readonly(BACKUP_PATH)

    try:
        backup_records = read_all_records(backup)
    finally:
        backup.close()

    if backup_records != live_records:
        raise RuntimeError(
            "Backup records do not match the current live database."
        )

    print("Backup verification: PASSED")


def verify_archive():
    if not ARCHIVE_PATH.is_file():
        raise RuntimeError("Doctor archive is missing.")

    archive = json.loads(
        ARCHIVE_PATH.read_text(encoding="utf-8")
    )

    branch = archive.get(
        "unverified_sharat_maxivision_page_doctors", []
    )
    homepage = archive.get(
        "unverified_homepage_doctors", []
    )

    if archive.get("original_hospital_id") != DUPLICATE_ID:
        raise RuntimeError("Unexpected archive hospital ID.")

    if len(branch) != 6 or len(homepage) != 6:
        raise RuntimeError("Expected 6 + 6 archived doctors.")

    print("Doctor archive verification: PASSED")
    print("Archived unverified doctors:", len(branch) + len(homepage))


def build_merged_record(primary, secondary):
    if primary["hospital_name"]["value"] != HOSPITAL_NAME:
        raise RuntimeError("Unexpected keeper hospital name.")

    if secondary["hospital_name"]["value"] != SECONDARY_NAME:
        raise RuntimeError("Unexpected secondary hospital name.")

    doctors = []

    for raw in secondary.get("doctors", []):
        doctor = normalize_branch_doctor(raw)

        if doctor is not None:
            doctors.append(doctor)

    actual_names = {doctor.name.value for doctor in doctors}

    if actual_names != EXPECTED_DOCTORS or len(doctors) != 6:
        raise RuntimeError(
            "The six expected branch doctors did not match."
        )

    merged = dict(primary)

    merged["contact_number"] = {
        "value": CONTACT_NUMBER,
        "source_url": BRANCH_URL,
        "confidence": "high",
    }

    # Keep the existing canonical branch facilities.
    merged["facilities"] = primary.get("facilities", [])

    merged["source_urls"] = [BRANCH_URL]

    merged["doctors"] = [
        doctor.model_dump(mode="json")
        for doctor in doctors
    ]

    merged["last_verified"] = "2026-12-15"

    hospital = Hospital.model_validate(merged)

    verified = get_verified_branch_doctors(hospital)

    if verified is None or len(verified) != 6:
        raise RuntimeError(
            "The official branch-roster validator rejected the record."
        )

    return hospital


def load_pair(connection):
    rows = connection.execute(
        """
        SELECT id, hospital_name, hospital_data
        FROM hospitals
        WHERE id IN (?, ?)
        ORDER BY id
        """,
        (KEEPER_ID, DUPLICATE_ID),
    ).fetchall()

    if len(rows) != 2:
        raise RuntimeError("Expected hospital IDs 1 and 14.")

    records = {
        row[0]: {
            "hospital_name": json.loads(row[2])["hospital_name"],
            **json.loads(row[2]),
        }
        for row in rows
    }

    return records[KEEPER_ID], records[DUPLICATE_ID]


def prepare_preview(connection):
    live_records = read_all_records(connection)

    if len(live_records) != EXPECTED_BEFORE:
        raise RuntimeError(
            f"Expected {EXPECTED_BEFORE} records; "
            f"found {len(live_records)}."
        )

    verify_backup(live_records)
    verify_archive()

    primary, secondary = load_pair(connection)
    hospital = build_merged_record(primary, secondary)

    return hospital


def print_preview(hospital):
    print("\n========== SHARAT MIGRATION PREVIEW ==========")
    print("Keep hospital ID:", KEEPER_ID)
    print("Remove hospital ID after approval:", DUPLICATE_ID)
    print("Expected records after migration:", EXPECTED_AFTER)
    print("Hospital:", hospital.hospital_name.value)
    print("Address:", hospital.address.value)
    print("Contact:", hospital.contact_number.value)
    print("Website:", hospital.website.value)
    print("Facilities:", len(hospital.facilities))
    print("Verified doctors:", len(hospital.doctors))

    for doctor in hospital.doctors:
        print("-", doctor.name.value)

    print("\nPREVIEW ONLY: database was not modified.")


def apply_migration(hospital):
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row

    try:
        connection.execute("BEGIN IMMEDIATE")

        # Recheck critical records inside the transaction.
        rows = connection.execute(
            """
            SELECT id, hospital_name, hospital_data
            FROM hospitals
            WHERE id IN (?, ?)
            ORDER BY id
            """,
            (KEEPER_ID, DUPLICATE_ID),
        ).fetchall()

        if len(rows) != 2:
            raise RuntimeError("Hospital records changed since preview.")

        current = {
            row["id"]: json.loads(row["hospital_data"])
            for row in rows
        }

        if current[KEEPER_ID]["hospital_name"]["value"] != HOSPITAL_NAME:
            raise RuntimeError("Keeper record changed.")

        if current[DUPLICATE_ID]["hospital_name"]["value"] != SECONDARY_NAME:
            raise RuntimeError("Duplicate record changed.")

        # Rebuild from the current transactional records.
        hospital = build_merged_record(
            current[KEEPER_ID],
            current[DUPLICATE_ID],
        )

        data = hospital.model_dump(mode="json")
        serialized = json.dumps(
            data,
            ensure_ascii=False,
        )
        content_hash = calculate_content_hash(data)

        connection.execute(
            """
            UPDATE hospitals
            SET hospital_data = ?,
                content_hash = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                serialized,
                content_hash,
                datetime.now().isoformat(timespec="seconds"),
                KEEPER_ID,
            ),
        )

        connection.execute(
            "DELETE FROM hospitals WHERE id = ?",
            (DUPLICATE_ID,),
        )

        count = connection.execute(
            "SELECT COUNT(*) FROM hospitals"
        ).fetchone()[0]

        if count != EXPECTED_AFTER:
            raise RuntimeError(
                f"Expected {EXPECTED_AFTER} records; found {count}."
            )

        remaining = connection.execute(
            "SELECT COUNT(*) FROM hospitals WHERE id = ?",
            (DUPLICATE_ID,),
        ).fetchone()[0]

        if remaining != 0:
            raise RuntimeError("Duplicate hospital still exists.")

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        if integrity != "ok":
            raise RuntimeError(f"Integrity check failed: {integrity}")

        connection.commit()

        print("\n========== MIGRATION SUCCESSFUL ==========")
        print("Updated keeper ID:", KEEPER_ID)
        print("Removed duplicate ID:", DUPLICATE_ID)
        print("Verified doctors retained:", len(hospital.doctors))
        print("Database records:", count)
        print("Database integrity:", integrity)

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply the migration. Without this flag, only preview.",
    )
    args = parser.parse_args()

    connection = connect_readonly(Path(DATABASE_PATH))

    try:
        hospital = prepare_preview(connection)
    finally:
        connection.close()

    print_preview(hospital)

    if args.apply:
        print("\nApplying migration...")
        apply_migration(hospital)
    else:
        print("\nTo apply later, use: python -m database.migrate_sharat_merge --apply")


if __name__ == "__main__":
    main()
