
"""
SQLite database management for WarangalEye Agent.
"""

import sqlite3
import json
import hashlib

from datetime import datetime
from urllib.parse import urlparse

from config.settings import DATABASE_PATH
from schemas.hospital import Hospital


# Official branch-specific doctor roster rules.
ROSTER_RULES = {
    "centre for sight, warangal": {
        "host": "centreforsight.net",
        "paths": {
            "/eye-hospitals-in-india/warangal",
            "/eye-hospitals-india/warangal",
        },
        "association": "Centre For Sight, Warangal",
    },
    "medivision warangal": {
        "host": "medivisioneyecare.com",
        "paths": {
            "/eye-hospital-in-warangal",
        },
        "association": "MediVision Warangal",
    },
    "sharat maxivision super speciality eye hospitals": {
        "host": "maxivisioneyehospital.com",
        "paths": {
            "/branches/warangal",
        },
        "association": "Sharat Maxivision, Warangal",
    },
    "centre for sight": {
        "host": "centreforsight.net",
        "paths": {
        "/eye-hospitals-in-india/warangal",
        "/eye-hospitals-india/warangal",
    },
    "association": "Centre For Sight, Warangal",
    },
}


def get_connection():
    """Create and return a database connection."""

    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row

    return connection


def initialize_database():
    """Create the hospitals table if it does not exist."""

    connection = get_connection()

    try:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS hospitals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hospital_name TEXT NOT NULL,
                hospital_data TEXT NOT NULL,
                content_hash TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        connection.commit()
        print("Database initialized successfully!")

    finally:
        connection.close()


def is_official_branch_url(url, roster_rule):
    """Check whether a URL belongs to the hospital's official Warangal branch page."""

    try:
        parsed = urlparse(url)

        hostname = (parsed.hostname or "").lower()
        path = parsed.path.rstrip("/").lower()

        allowed_hosts = {
            roster_rule["host"],
            "www." + roster_rule["host"],
        }

        return (
            parsed.scheme in {"http", "https"}
            and hostname in allowed_hosts
            and path in roster_rule["paths"]
        )

    except (TypeError, ValueError):
        return False



def get_verified_branch_doctors(hospital):
    """
    Verify every doctor's identity, association and available
    details against the official Warangal branch page.
    """

    hospital_name = hospital.hospital_name.value.strip().lower()
    roster_rule = ROSTER_RULES.get(hospital_name)

    if not roster_rule:
        return None

    def valid_evidence(evidence):
        if evidence.value == "Not available":
            return True

        return is_official_branch_url(
            evidence.source_url,
            roster_rule,
        )

    verified_doctors = []

    for doctor in hospital.doctors:
        association = doctor.hospital_association

        evidence_fields = [
            doctor.name,
            doctor.qualification,
            doctor.specialization,
            doctor.experience,
            doctor.consultation_timings,
            doctor.hospital_association,
        ]

        valid_doctor = (
            doctor.name.value != "Not available"
            and association.value.strip().lower()
            == roster_rule["association"].lower()
            and bool(doctor.source_urls)
            and all(
                is_official_branch_url(url, roster_rule)
                for url in doctor.source_urls
            )
            and all(
                valid_evidence(field)
                for field in evidence_fields
            )
        )

        if not valid_doctor:
            return None

        verified_doctors.append(doctor)

    if not verified_doctors:
        return None

    return verified_doctors



def merge_general_doctors(old_doctors, new_doctors):
    """Preserve the existing merge behavior for other hospitals."""

    doctors = {
        doctor.name.value.strip().lower(): doctor
        for doctor in old_doctors
        if doctor.name.value != "Not available"
    }

    for new_doctor in new_doctors:

        doctor_key = new_doctor.name.value.strip().lower()

        if new_doctor.name.value == "Not available":
            continue

        if doctor_key in doctors:

            old_doctor = doctors[doctor_key]

            for field_name in [
                "name",
                "qualification",
                "specialization",
                "experience",
                "consultation_timings",
                "hospital_association",
            ]:

                new_field = getattr(new_doctor, field_name)

                if new_field.value == "Not available":
                    setattr(
                        new_doctor,
                        field_name,
                        getattr(old_doctor, field_name),
                    )

            new_doctor.source_urls = sorted(set(
                old_doctor.source_urls
                + new_doctor.source_urls
            ))

        doctors[doctor_key] = new_doctor

    return list(doctors.values())


def normalize_for_hash(data):
    """
    Normalize data before hashing.

    Dictionary key order is ignored.
    Order of facilities, doctors and source URLs
    is ignored because these are collection fields.
    """

    if isinstance(data, dict):

        return {
            key: normalize_for_hash(value)
            for key, value in data.items()
        }

    if isinstance(data, list):

        normalized_items = [
            normalize_for_hash(item)
            for item in data
        ]

        return normalized_items

    return data


def canonicalize_hospital_data(hospital_data):
    """
    Create a consistent representation for hashing.

    Sort unordered collections without changing the
    original hospital data used for email display.
    """

    normalized = normalize_for_hash(hospital_data)

    def sort_collections(value):

        if isinstance(value, dict):

            result = {}

            for key, item in value.items():

                item = sort_collections(item)

                if (
                    isinstance(item, list)
                    and key in {
                        "facilities",
                        "doctors",
                        "source_urls",
                    }
                ):
                    item = sorted(
                        item,
                        key=lambda entry: json.dumps(
                            entry,
                            sort_keys=True,
                            ensure_ascii=False,
                        ),
                    )

                result[key] = item

            return result

        if isinstance(value, list):
            return [sort_collections(item) for item in value]

        return value

    return sort_collections(normalized)


def calculate_content_hash(hospital_data):
    """Generate a stable SHA-256 hash for hospital information."""

    canonical_data = canonicalize_hospital_data(hospital_data)

    serialized_data = json.dumps(
        canonical_data,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    return hashlib.sha256(
        serialized_data.encode("utf-8")
    ).hexdigest()


def save_hospital(hospital):
    """
    Insert or safely merge hospital information.

    Returns:
        {
            "status": "NEW" | "UPDATED" | "NO_CHANGE",
            "roster_verified": True | False | None,
            "hospital_name": str
        }
    """

    connection = get_connection()

    try:

        hospital_name = hospital.hospital_name.value
        hospital_key = hospital_name.strip().lower()

        current_time = datetime.now().astimezone().isoformat()

        existing = connection.execute("""
            SELECT id, hospital_data, content_hash
            FROM hospitals
            WHERE LOWER(TRIM(hospital_name)) = LOWER(TRIM(?))
        """, (hospital_name,)).fetchone()

        # Check whether this hospital has a strict branch roster rule.
        is_roster_hospital = hospital_key in ROSTER_RULES

        # None means roster verification is not applicable.
        roster_verified = None

        if existing:

            old_hospital = Hospital.model_validate(
                json.loads(existing["hospital_data"])
            )

            # Preserve old hospital evidence when new information is unavailable.
            hospital_fields = [
                "hospital_name",
                "address",
                "contact_number",
                "working_hours",
                "website",
                "google_maps_link",
                "rating",
            ]

            for field_name in hospital_fields:

                new_field = getattr(hospital, field_name)
                old_field = getattr(old_hospital, field_name)

                if new_field.value == "Not available":
                    setattr(hospital, field_name, old_field)

            # Merge facilities without duplicating them.
            facilities = {
                item.value.strip().lower(): item
                for item in old_hospital.facilities
            }

            for item in hospital.facilities:

                if item.value != "Not available":
                    facilities[item.value.strip().lower()] = item

            hospital.facilities = list(facilities.values())

            # Handle doctor rosters.
            if is_roster_hospital:

                verified_doctors = get_verified_branch_doctors(hospital)

                roster_verified = verified_doctors is not None

                if roster_verified:

                    hospital.doctors = verified_doctors

                    print(
                        f"Verified branch roster updated: "
                        f"{hospital_name} "
                        f"({len(verified_doctors)} doctors)"
                    )

                else:

                    # Do not replace a roster with empty or unverified data.
                    hospital.doctors = old_hospital.doctors

                    print(
                        f"WARNING: Roster verification failed for "
                        f"{hospital_name}. "
                        f"Preserving previous doctor list."
                    )

            else:

                # Other hospitals retain their existing merge behavior.
                hospital.doctors = merge_general_doctors(
                    old_hospital.doctors,
                    hospital.doctors,
                )

            # Preserve previously collected source URLs deterministically.
            hospital.source_urls = sorted(set(
                old_hospital.source_urls
                + hospital.source_urls
            ))

            if hospital.last_verified == "Not available":
                hospital.last_verified = old_hospital.last_verified

            print(f"Merged existing hospital: {hospital_name}")

            record_id = existing["id"]

            # Serialize the updated hospital information.
            hospital_data_dict = hospital.model_dump(mode="json")

            content_hash = calculate_content_hash(
                hospital_data_dict
            )

            # Calculate the old record's canonical hash.
            # This also supports records created before this hash format.
            old_data_dict = old_hospital.model_dump(mode="json")

            old_hash = calculate_content_hash(
                old_data_dict
            )

            stored_hash = existing["content_hash"]

            # Avoid updating the database if nothing changed.
            if (
                stored_hash == content_hash
                or old_hash == content_hash
            ):

                print(
                    f"No changes detected for {hospital_name}."
                )

                return {
                    "status": "NO_CHANGE",
                    "roster_verified": roster_verified,
                    "hospital_name": hospital_name,
                }

            # Update only when the actual content has changed.
            hospital_data = hospital.model_dump_json()

            connection.execute("""
                UPDATE hospitals
                SET hospital_data = ?,
                    content_hash = ?,
                    updated_at = ?
                WHERE id = ?
            """, (
                hospital_data,
                content_hash,
                current_time,
                record_id,
            ))

            connection.commit()

            print(
                f"Hospital information updated: {hospital_name}"
            )

            return {
                "status": "UPDATED",
                "roster_verified": roster_verified,
                "hospital_name": hospital_name,
            }

        else:

            # New hospitals must also pass roster verification.
            if is_roster_hospital:

                verified_doctors = get_verified_branch_doctors(hospital)

                roster_verified = verified_doctors is not None

                if roster_verified:

                    hospital.doctors = verified_doctors

                    print(
                        f"Verified initial branch roster: "
                        f"{hospital_name} "
                        f"({len(verified_doctors)} doctors)"
                    )

                else:

                    hospital.doctors = []

                    print(
                        f"WARNING: No verified doctor roster available "
                        f"for new hospital {hospital_name}."
                    )

            print(f"Saving new hospital: {hospital_name}")

            hospital_data_dict = hospital.model_dump(mode="json")

            content_hash = calculate_content_hash(
                hospital_data_dict
            )

            hospital_data = hospital.model_dump_json()

            connection.execute("""
                INSERT INTO hospitals (
                    hospital_name,
                    hospital_data,
                    content_hash,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                hospital_name,
                hospital_data,
                content_hash,
                current_time,
                current_time,
            ))

            connection.commit()

            print(
                f"New hospital saved successfully: {hospital_name}"
            )

            return {
                "status": "NEW",
                "roster_verified": roster_verified,
                "hospital_name": hospital_name,
            }

    finally:
        connection.close()


def get_all_hospitals():
    """Retrieve all saved hospital records."""

    connection = get_connection()

    try:

        rows = connection.execute("""
            SELECT *
            FROM hospitals
            ORDER BY hospital_name
        """).fetchall()

        return [
            {
                "id": row["id"],
                "hospital_name": row["hospital_name"],
                "hospital_data": json.loads(row["hospital_data"]),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]

    finally:
        connection.close()
