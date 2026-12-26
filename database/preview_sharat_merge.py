
import json
import sqlite3

from config.settings import DATABASE_PATH
from database.db import (
    ROSTER_RULES,
    get_verified_branch_doctors,
    is_official_branch_url,
)
from schemas.hospital import Hospital
from schemas.doctor import Doctor, Evidence


KEEPER_ID = 1
DUPLICATE_ID = 14

BRANCH_URL = (
    "https://www.maxivisioneyehospital.com/branches/warangal"
)

HOSPITAL_NAME = "Sharat Maxivision Super Speciality Eye Hospitals"
SECONDARY_NAME = "Maxivision Eye Hospital"

CONTACT_NUMBER = "+91 9240 214 612"
REVIEW_DATE = "2026-12-15"

ROSTER_RULE = ROSTER_RULES[HOSPITAL_NAME.lower()]


def normalize_evidence(raw):
    """Convert legacy evidence into the current Evidence schema."""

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
    """Accept only doctors sourced from the approved Warangal branch page."""

    sources = raw.get("source_urls", [])

    if not sources or not all(
        is_official_branch_url(url, ROSTER_RULE)
        for url in sources
    ):
        return None

    name = normalize_evidence(raw.get("name"))
    experience = normalize_evidence(raw.get("experience"))
    timings = normalize_evidence(raw.get("consultation_timings"))

    if name.value == "Not available":
        return None

    # Legacy extraction incorrectly placed experience in specialization.
    # Do not treat that value as a medical specialization.
    specialization = Evidence()

    association = Evidence(
        value=ROSTER_RULE["association"],
        source_url=BRANCH_URL,
        confidence="high",
    )

    return Doctor(
        name=name,
        specialization=specialization,
        experience=experience,
        consultation_timings=timings,
        hospital_association=association,
        source_urls=sources,
    )


def main():
    """Generate a read-only preview of the proposed Sharat merge."""

    db_path = DATABASE_PATH.resolve()

    connection = sqlite3.connect(
        f"{db_path.as_uri()}?mode=ro",
        uri=True,
    )
    connection.row_factory = sqlite3.Row

    try:
        connection.execute("PRAGMA query_only = ON")

        rows = connection.execute(
            """
            SELECT id, hospital_name, hospital_data
            FROM hospitals
            WHERE id IN (?, ?)
            ORDER BY id
            """,
            (KEEPER_ID, DUPLICATE_ID),
        ).fetchall()

        records = {
            row["id"]: json.loads(row["hospital_data"])
            for row in rows
        }

        if set(records) != {KEEPER_ID, DUPLICATE_ID}:
            raise RuntimeError(
                "Expected Sharat hospital records are missing."
            )

        primary = records[KEEPER_ID]
        secondary = records[DUPLICATE_ID]

        if primary["hospital_name"]["value"] != HOSPITAL_NAME:
            raise RuntimeError("Unexpected keeper hospital name.")

        if secondary["hospital_name"]["value"] != SECONDARY_NAME:
            raise RuntimeError("Unexpected secondary hospital name.")

        # Select only doctors from the official Warangal branch page.
        eligible_doctors = []

        for raw in secondary.get("doctors", []):
            doctor = normalize_branch_doctor(raw)

            if doctor is not None:
                eligible_doctors.append(doctor)

        # Start with the existing canonical hospital record.
        merged = dict(primary)

        # Contact number sourced from the official Warangal branch page.
        merged["contact_number"] = {
            "value": CONTACT_NUMBER,
            "source_url": BRANCH_URL,
            "confidence": "high",
        }

        # Retain only facilities already supported by the official
        # Warangal branch record. Do not import regional directory data.
        merged["facilities"] = primary.get("facilities", [])

        # Keep only the official branch URL as the hospital source.
        merged["source_urls"] = [BRANCH_URL]

        # Add only the six eligible branch doctors.
        merged["doctors"] = [
            doctor.model_dump()
            for doctor in eligible_doctors
        ]

        # Record the date of this review.
        merged["last_verified"] = REVIEW_DATE

        # Validate the proposed record using the existing Pydantic schema.
        hospital = Hospital.model_validate(merged)

        # Run the existing strict branch-roster validator.
        verified = get_verified_branch_doctors(hospital)

        if verified is None:
            raise RuntimeError(
                "The existing branch-roster validator rejected the preview."
            )

        print("\n========== SHARAT MERGE PREVIEW ==========")

        print(f"Keeper ID: {KEEPER_ID}")
        print(f"Secondary ID: {DUPLICATE_ID}")

        print(
            "Doctors in secondary record:",
            len(secondary.get("doctors", [])),
        )

        print("Eligible branch doctors:", len(eligible_doctors))
        print("Verified branch doctors:", len(verified))

        print("\nVerified doctors:")

        for doctor in verified:
            print(
                f"- {doctor.name.value} | "
                f"{doctor.experience.value} | "
                f"Specialization: {doctor.specialization.value}"
            )

        print("\nHospital contact:", hospital.contact_number.value)
        print("Hospital address:", hospital.address.value)
        print("Hospital website:", hospital.website.value)
        print("Facilities after merge:", len(hospital.facilities))
        print("Hospital source URLs:", hospital.source_urls)
        print("Last reviewed:", hospital.last_verified)

        print(
            "\nUnselected doctors remaining in ID 14:",
            len(secondary.get("doctors", [])) - len(eligible_doctors),
        )

        print("\nFull proposed merged record:")

        print(
            json.dumps(
                hospital.model_dump(),
                indent=2,
                ensure_ascii=False,
            )
        )

        print("\nPREVIEW ONLY: no database records were modified.")

    finally:
        connection.close()


if __name__ == "__main__":
    main()
