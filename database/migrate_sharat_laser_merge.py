"""
Safe archival/merge migration for legacy Sharat Laser Eye Hospital (ID 13).

The verified Sharat Maxivision record (ID 1) is intentionally left unchanged.
The complete legacy ID 13 record, including all 18 questionable doctors and
its source URLs, is archived as JSON before ID 13 is deleted.

Default: preview only.
Apply: python -m database.migrate_sharat_laser_merge --apply
"""

import argparse
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from config.settings import DATABASE_PATH

KEEPER_ID = 1
LEGACY_ID = 13
EXPECTED_KEEPER_NAME = "Sharat Maxivision Super Speciality Eye Hospitals"
EXPECTED_LEGACY_NAME = "Sharat laser Eye Hospital"
CONFIRMATION = "ARCHIVE SHARAT LASER LEGACY RECORD"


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
        rows = conn.execute(
            """
            SELECT id, hospital_name, hospital_data
            FROM hospitals
            WHERE id IN (?, ?)
            ORDER BY id
            """,
            (KEEPER_ID, LEGACY_ID),
        ).fetchall()

        by_id = {row["id"]: row for row in rows}
        if KEEPER_ID not in by_id or LEGACY_ID not in by_id:
            raise SystemExit("Safety stop: expected keeper or legacy record is missing.")

        keeper = by_id[KEEPER_ID]
        legacy = by_id[LEGACY_ID]

        if keeper["hospital_name"] != EXPECTED_KEEPER_NAME:
            raise SystemExit(
                f"Safety stop: ID {KEEPER_ID} has unexpected name "
                f"{keeper['hospital_name']!r}"
            )
        if legacy["hospital_name"] != EXPECTED_LEGACY_NAME:
            raise SystemExit(
                f"Safety stop: ID {LEGACY_ID} has unexpected name "
                f"{legacy['hospital_name']!r}"
            )

        keeper_data = json.loads(keeper["hospital_data"])
        legacy_data = json.loads(legacy["hospital_data"])

        print("\n========== SHARAT LASER LEGACY MERGE PREVIEW ==========")
        print(f"Database: {db_path}")
        print(f"Keeper: ID {KEEPER_ID} — {keeper['hospital_name']}")
        print(f"Legacy record: ID {LEGACY_ID} — {legacy['hospital_name']}")
        print(f"Legacy doctors to archive: {len(legacy_data.get('doctors', []))}")
        print(f"Legacy facilities: {len(legacy_data.get('facilities', []))}")
        print(f"Legacy source URLs: {len(legacy_data.get('source_urls', []))}")
        print(f"Keeper verified doctors preserved: {len(keeper_data.get('doctors', []))}")
        print(f"Keeper facilities preserved: {len(keeper_data.get('facilities', []))}")
        print("Keeper record: NOT MODIFIED")
        print("Legacy record: full hospital_data and metadata will be archived")
        print("No legacy doctors will be transferred to the keeper")
        print("Preview only; database has NOT been modified.")

        if not args.apply:
            return

        typed = input(f"\nType exactly '{CONFIRMATION}' to continue: ").strip()
        if typed != CONFIRMATION:
            print("Confirmation did not match. No changes made.")
            return

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = db_path.with_name(
            f"warangaleye_before_sharat_laser_merge_{timestamp}.db"
        )
        archive_path = db_path.with_name(
            f"sharat_laser_legacy_archive_{timestamp}.json"
        )

        backup_conn = sqlite3.connect(backup_path)
        try:
            conn.backup(backup_conn)
        finally:
            backup_conn.close()

        archive_payload = {
            "archived_at": datetime.now().isoformat(timespec="seconds"),
            "reason": (
                "Legacy Sharat Laser Eye Hospital record consolidated into "
                "the verified Sharat Maxivision record. The old roster was "
                "not branch-verified and was not transferred."
            ),
            "legacy_record": {
                "id": legacy["id"],
                "hospital_name": legacy["hospital_name"],
                "hospital_data": legacy_data,
            },
            "keeper_record_preserved": {
                "id": keeper["id"],
                "hospital_name": keeper["hospital_name"],
            },
        }
        with archive_path.open("w", encoding="utf-8") as f:
            json.dump(archive_payload, f, ensure_ascii=False, indent=2)

        # Delete only the exact legacy row after backup and archive are written.
        cursor = conn.execute(
            "DELETE FROM hospitals WHERE id=? AND hospital_name=?",
            (LEGACY_ID, EXPECTED_LEGACY_NAME),
        )
        if cursor.rowcount != 1:
            conn.rollback()
            raise SystemExit("Safety stop: expected exactly one legacy row to be deleted.")

        conn.commit()
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        remaining = conn.execute(
            "SELECT COUNT(*) FROM hospitals WHERE id=?",
            (LEGACY_ID,),
        ).fetchone()[0]
        keeper_check = conn.execute(
            "SELECT hospital_name, hospital_data FROM hospitals WHERE id=?",
            (KEEPER_ID,),
        ).fetchone()

        print("\nMIGRATION APPLIED SUCCESSFULLY")
        print(f"Database backup: {backup_path}")
        print(f"Full legacy record archive: {archive_path}")
        print("Legacy ID 13 remaining in database:", remaining)
        print("Keeper record:", keeper_check["hospital_name"])
        print(
            "Keeper doctor count:",
            len(json.loads(keeper_check["hospital_data"]).get("doctors", [])),
        )
        print("Database integrity:", integrity)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
