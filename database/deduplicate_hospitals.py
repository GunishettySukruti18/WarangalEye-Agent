import json
import sqlite3
from pathlib import Path
import hashlib

from config.settings import DATABASE_PATH
from database.db import calculate_content_hash

KEEPER_IDS = (3, 9)
DUPLICATE_IDS = (11, 15)

EXPECTED_TOTAL = 15
EXPECTED_FINAL_TOTAL = 13

BACKUP_PATH = Path(DATABASE_PATH).with_name(
    "warangaleye_before_dedupe_20261214.db"
)


def sha256_file(path):
    digest = hashlib.sha256()

    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def verify_backup():
    if not BACKUP_PATH.exists():
        raise FileNotFoundError("Verified database backup is missing.")

    live_hash = sha256_file(Path(DATABASE_PATH))
    backup_hash = sha256_file(BACKUP_PATH)

    if live_hash != backup_hash:
        raise RuntimeError(
            "Backup hash does not match live database. Migration cancelled."
        )

    print("Backup verification: PASSED")


def main():
    db_path = Path(DATABASE_PATH)
    
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    

    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        verify_backup()

        # Confirm the database contains exactly the expected records.
        total = connection.execute(
            "SELECT COUNT(*) FROM hospitals"
        ).fetchone()[0]

        if total != EXPECTED_TOTAL:
            raise RuntimeError(
                f"Expected {EXPECTED_TOTAL} records, found {total}. "
                "Migration cancelled."
            )

        # Load the approved merged records from the read-only preview logic.
        from database.preview_deduplication import merge_records

        groups = [
            (3, 11, "Centre For Sight, Warangal"),
            (9, 15, "Dr Agarwals Eye Hospital"),
        ]

        merged_records = {}

        for keeper_id, duplicate_id, expected_name in groups:
            keeper = connection.execute(
                "SELECT hospital_name, hospital_data FROM hospitals WHERE id = ?",
                (keeper_id,),
            ).fetchone()

            duplicate = connection.execute(
                "SELECT hospital_name, hospital_data FROM hospitals WHERE id = ?",
                (duplicate_id,),
            ).fetchone()

            if keeper is None or duplicate is None:
                raise RuntimeError(
                    f"Missing expected records: {keeper_id}, {duplicate_id}"
                )

            expected_duplicate_names = {
                11: "Centre For Sight",
                15: "Dr Agarwals Eye Hospital, Warangal",
            }

            if keeper["hospital_name"] != expected_name:
                raise RuntimeError(
                    f"Unexpected keeper name for ID {keeper_id}: "
                    f"{keeper['hospital_name']}"
                )

            if duplicate["hospital_name"] != expected_duplicate_names[duplicate_id]:
                raise RuntimeError(
                    f"Unexpected duplicate name for ID {duplicate_id}: "
                    f"{duplicate['hospital_name']}"
                )

            primary_data = json.loads(keeper["hospital_data"])
            secondary_data = json.loads(duplicate["hospital_data"])

            merged = merge_records(primary_data, secondary_data)
            merged_records[keeper_id] = merged

        # Update keeper records with approved merged data.
        for keeper_id, merged in merged_records.items():
            new_data = json.dumps(
                merged,
                ensure_ascii=False,
                sort_keys=True,
            )

            new_hash = calculate_content_hash(merged)

            connection.execute(
                """
                UPDATE hospitals
                SET hospital_data = ?,
                    content_hash = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (new_data, new_hash, keeper_id),
            )

        # Delete only the two approved duplicate IDs.
        for duplicate_id in DUPLICATE_IDS:
            connection.execute(
                "DELETE FROM hospitals WHERE id = ?",
                (duplicate_id,),
            )

        # Verify final count before committing.
        final_total = connection.execute(
            "SELECT COUNT(*) FROM hospitals"
        ).fetchone()[0]

        if final_total != EXPECTED_FINAL_TOTAL:
            raise RuntimeError(
                f"Expected {EXPECTED_FINAL_TOTAL} records after merge, "
                f"found {final_total}."
            )

        # Verify keeper records still exist.
        for keeper_id in KEEPER_IDS:
            exists = connection.execute(
                "SELECT 1 FROM hospitals WHERE id = ?",
                (keeper_id,),
            ).fetchone()

            if exists is None:
                raise RuntimeError(
                    f"Keeper record {keeper_id} is missing."
                )

        # Verify duplicate IDs are gone.
        for duplicate_id in DUPLICATE_IDS:
            exists = connection.execute(
                "SELECT 1 FROM hospitals WHERE id = ?",
                (duplicate_id,),
            ).fetchone()

            if exists is not None:
                raise RuntimeError(
                    f"Duplicate record {duplicate_id} still exists."
                )

        # Verify SQLite database integrity.
        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        if integrity != "ok":
            raise RuntimeError(
                f"Database integrity check failed: {integrity}"
            )

        connection.commit()

        print("\n========== MIGRATION SUCCESSFUL ==========")
        print("Centre For Sight: kept ID 3, removed ID 11")
        print("Dr Agarwals: kept ID 9, removed ID 15")
        print(f"Hospital records before: {total}")
        print(f"Hospital records after: {final_total}")
        print(f"Database integrity: {integrity}")

    except Exception:
        connection.rollback()
        print("\nMIGRATION FAILED - all changes rolled back.")
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    main()
    