
"""
Actual migration:
Centre For Sight + Kakathiya Eye Hospital

Creates and verifies an archive before changing the database.
"""

import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from database.db import calculate_content_hash


DB_PATH = Path("database/warangaleye.db")

BACKUP_PATH = Path(
    "database/warangaleye_before_centre_kakathiya_merge_20261215_191702.db"
)

NEW_NAME = "Centre For Sight at Kakathiya Eye Hospital, Warangal"

ARCHIVE_PATH = Path(
    f"database/centre_kakathiya_archive_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
)


def main():
    if not DB_PATH.exists():
        raise FileNotFoundError("Original database not found.")

    if not BACKUP_PATH.exists():
        raise FileNotFoundError("Verified backup not found.")

    if ARCHIVE_PATH.exists():
        raise FileExistsError("Archive already exists. Stopping safely.")

    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row

    try:
        rows = connection.execute(
            """
            SELECT id, hospital_name, hospital_data,
                   content_hash, created_at, updated_at
            FROM hospitals
            WHERE id IN (3, 6)
            ORDER BY id
            """
        ).fetchall()

        if len(rows) != 2:
            raise RuntimeError("Expected both hospital records. Stopping.")

        records = {row["id"]: dict(row) for row in rows}
        primary = records[3]
        secondary = records[6]

        if primary["hospital_name"] != "Centre For Sight, Warangal":
            raise RuntimeError("ID 3 name differs from the reviewed preview.")

        if secondary["hospital_name"] != "Kakathiya Eye Hospital":
            raise RuntimeError("ID 6 name differs from the reviewed preview.")

        primary_data = json.loads(primary["hospital_data"])
        secondary_data = json.loads(secondary["hospital_data"])

        if len(primary_data.get("doctors", [])) != 4:
            raise RuntimeError("Primary doctor count changed. Stopping.")

        if len(primary_data.get("facilities", [])) != 3:
            raise RuntimeError("Primary facility count changed. Stopping.")

        if len(secondary_data.get("doctors", [])) != 2:
            raise RuntimeError("Secondary doctor count changed. Stopping.")

        if connection.execute(
            "SELECT COUNT(*) FROM hospitals"
        ).fetchone()[0] != 11:
            raise RuntimeError("Hospital count changed from preview. Stopping.")

        # Archive the complete original ID 6 database row.
        archive_payload = {
            "archive_created_at": datetime.now().astimezone().isoformat(),
            "reason": "Consolidation into Centre For Sight at Kakathiya Eye Hospital, Warangal",
            "original_database_record": secondary,
        }

        with ARCHIVE_PATH.open("x", encoding="utf-8") as file:
            json.dump(
                archive_payload,
                file,
                ensure_ascii=False,
                indent=2,
            )
            file.flush()
            os.fsync(file.fileno())

        # Verify the archive can be read and matches the original record.
        with ARCHIVE_PATH.open("r", encoding="utf-8") as file:
            verified_archive = json.load(file)

        if verified_archive["original_database_record"] != secondary:
            raise RuntimeError(
                "Archive verification failed. Database was not changed."
            )

        print("Archive created and verified:", ARCHIVE_PATH)

        # Prepare the renamed primary record.
        primary_data["hospital_name"]["value"] = NEW_NAME

        new_hash = calculate_content_hash(primary_data)

        new_json = json.dumps(
            primary_data,
            ensure_ascii=False,
            indent=2,
        )

        # Apply both database changes in one transaction.
        connection.execute("BEGIN IMMEDIATE")

        connection.execute(
            """
            UPDATE hospitals
            SET hospital_name = ?,
                hospital_data = ?,
                content_hash = ?,
                updated_at = ?
            WHERE id = 3
            """,
            (
                NEW_NAME,
                new_json,
                new_hash,
                datetime.now().astimezone().isoformat(),
            ),
        )

        deleted = connection.execute(
            "DELETE FROM hospitals WHERE id = 6"
        )

        if deleted.rowcount != 1:
            raise RuntimeError("Expected exactly one ID 6 record to be removed.")

        # Verify the final state before committing.
        final_count = connection.execute(
            "SELECT COUNT(*) FROM hospitals"
        ).fetchone()[0]

        final_record = connection.execute(
            "SELECT hospital_name, hospital_data, content_hash "
            "FROM hospitals WHERE id = 3"
        ).fetchone()

        if final_count != 10:
            raise RuntimeError("Unexpected final hospital count.")

        if final_record is None or final_record["hospital_name"] != NEW_NAME:
            raise RuntimeError("Primary record name verification failed.")

        final_data = json.loads(final_record["hospital_data"])

        if len(final_data.get("doctors", [])) != 4:
            raise RuntimeError("Primary doctor roster verification failed.")

        if len(final_data.get("facilities", [])) != 3:
            raise RuntimeError("Primary facilities verification failed.")

        if final_record["content_hash"] != calculate_content_hash(final_data):
            raise RuntimeError("Content hash verification failed.")

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        if integrity != "ok":
            raise RuntimeError(f"SQLite integrity check failed: {integrity}")

        connection.commit()

        print("\nMIGRATION SUCCESSFUL")
        print("Primary record ID: 3")
        print("New hospital name:", NEW_NAME)
        print("Doctors retained:", len(final_data["doctors"]))
        print("Facilities retained:", len(final_data["facilities"]))
        print("Archived record ID: 6")
        print("Archive:", ARCHIVE_PATH)
        print("Active hospital count:", final_count)
        print("Content hash: verified")
        print("SQLite integrity:", integrity)

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    main()
