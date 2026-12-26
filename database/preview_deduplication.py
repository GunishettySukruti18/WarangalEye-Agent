import json
import sqlite3
from pathlib import Path

from config.settings import DATABASE_PATH
from database.db import canonical_hospital_key, calculate_content_hash


def get_name(record):
    return record["hospital_name"]["value"]


def merge_evidence(primary, secondary):
    """Prefer available primary evidence; otherwise use secondary."""
    if primary.get("value") != "Not available":
        return primary
    return secondary


def merge_facilities(primary, secondary):
    merged = []
    seen = set()

    for item in primary + secondary:
        key = item.get("value", "").strip().casefold()

        if key and key not in seen:
            seen.add(key)
            merged.append(item)

    return merged


def merge_doctors(primary, secondary):
    merged = []
    seen = set()

    for doctor in primary + secondary:
        name = doctor.get("name", {}).get("value", "").strip().casefold()

        if name and name not in seen:
            seen.add(name)
            merged.append(doctor)

    return merged


def merge_records(primary, secondary):
    merged = dict(primary)

    evidence_fields = [
        "hospital_name",
        "address",
        "contact_number",
        "working_hours",
        "website",
    ]

    for field in evidence_fields:
        merged[field] = merge_evidence(
            primary.get(field, {}),
            secondary.get(field, {}),
        )

    # Centre For Sight: retain the more detailed branch address.
    if (
        get_name(primary).casefold() == "centre for sight, warangal"
        and secondary.get("address", {}).get("value") != "Not available"
    ):
        merged["address"] = secondary["address"]

    merged["facilities"] = merge_facilities(
        primary.get("facilities", []),
        secondary.get("facilities", []),
    )

    merged["doctors"] = merge_doctors(
        primary.get("doctors", []),
        secondary.get("doctors", []),
    )

    merged["source_urls"] = sorted(
        set(primary.get("source_urls", []))
        | set(secondary.get("source_urls", []))
    )

    dates = [
        date for date in [
            primary.get("last_verified"),
            secondary.get("last_verified"),
        ]
        if date and date != "Not available"
    ]

    merged["last_verified"] = max(dates) if dates else "Not available"

    return merged


def main():
    db_path = Path(DATABASE_PATH)

    # Open the database in read-only mode.
    connection = sqlite3.connect(
        f"{db_path.resolve().as_uri()}?mode=ro",
        uri=True,
    )
    connection.row_factory = sqlite3.Row

    try:
        connection.execute("PRAGMA query_only = ON")

        rows = connection.execute("""
            SELECT id, hospital_name, hospital_data
            FROM hospitals
            ORDER BY id
        """).fetchall()

        records = {}

        for row in rows:
            records[row["id"]] = {
                "id": row["id"],
                "name": row["hospital_name"],
                "data": json.loads(row["hospital_data"]),
            }

        duplicate_groups = {
            "centre for sight warangal": (3, 11),
            "dr agarwals eye hospital warangal": (9, 15),
        }

        print("\n========== READ-ONLY DEDUPLICATION PREVIEW ==========")

        for expected_key, (primary_id, secondary_id) in duplicate_groups.items():
            if primary_id not in records or secondary_id not in records:
                raise ValueError(f"Missing expected database IDs: {primary_id}, {secondary_id}")

            primary = records[primary_id]
            secondary = records[secondary_id]

            if canonical_hospital_key(primary["name"]) != expected_key:
                raise ValueError(f"Unexpected primary record: {primary['name']}")

            if canonical_hospital_key(secondary["name"]) != expected_key:
                raise ValueError(f"Unexpected secondary record: {secondary['name']}")

            merged = merge_records(primary["data"], secondary["data"])

            print(f"\n--- {primary['name']} ---")
            print(f"Keeping ID: {primary_id}")
            print(f"Duplicate ID to review: {secondary_id}")
            print(f"Facilities after merge: {len(merged['facilities'])}")
            print(f"Doctors after merge: {len(merged['doctors'])}")
            print(f"Address: {merged['address']['value']}")
            print(f"Contact: {merged['contact_number']['value']}")
            print(f"Working hours: {merged['working_hours']['value']}")
            print(f"Source URLs: {len(merged['source_urls'])}")
            print(f"Content hash: {calculate_content_hash(merged)}")

            print("\nMerged record:")
            print(json.dumps(merged, indent=2, ensure_ascii=False))

        print("\n========== PREVIEW COMPLETE ==========")
        print("No database records were modified or deleted.")

    finally:
        connection.close()


if __name__ == "__main__":
    main()