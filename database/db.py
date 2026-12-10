
"""
SQLite database management for WarangalEye Agent.
"""

import sqlite3
import json
from datetime import datetime
from config.settings import DATABASE_PATH
from schemas.hospital import Hospital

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




def save_hospital(hospital):
    """Insert or safely merge hospital information."""

    import hashlib

    connection = get_connection()

    try:
        hospital_name = hospital.hospital_name.value
        current_time = datetime.now().astimezone().isoformat()

        existing = connection.execute("""
            SELECT id, hospital_data FROM hospitals
            WHERE LOWER(TRIM(hospital_name)) = LOWER(TRIM(?))
        """, (hospital_name,)).fetchone()

        if existing:
            old_hospital = Hospital.model_validate(
                json.loads(existing["hospital_data"])
            )

            # Preserve old evidence when new information is unavailable.
            hospital_fields = [
                "hospital_name",
                "address",
                "contact_number",
                "working_hours",
                "website",
                "google_maps_link",
                "rating"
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

            # Merge doctors using their names.
            doctors = {
                doctor.name.value.strip().lower(): doctor
                for doctor in old_hospital.doctors
                if doctor.name.value != "Not available"
            }

            for new_doctor in hospital.doctors:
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
                        "consultation_timings"
                    ]:
                        new_field = getattr(new_doctor, field_name)

                        if new_field.value == "Not available":
                            setattr(
                                new_doctor,
                                field_name,
                                getattr(old_doctor, field_name)
                            )

                    new_doctor.source_urls = list(set(
                        old_doctor.source_urls
                        + new_doctor.source_urls
                    ))

                doctors[doctor_key] = new_doctor

            hospital.doctors = list(doctors.values())

            # Preserve previously collected source URLs.
            hospital.source_urls = list(set(
                old_hospital.source_urls
                + hospital.source_urls
            ))

            if hospital.last_verified == "Not available":
                hospital.last_verified = old_hospital.last_verified

            print(f"Merged existing hospital: {hospital_name}")

            record_id = existing["id"]

            operation = """
                UPDATE hospitals
                SET hospital_data = ?,
                    content_hash = ?,
                    updated_at = ?
                WHERE id = ?
            """

        else:
            print(f"Saving new hospital: {hospital_name}")
            record_id = None

        hospital_data = hospital.model_dump_json()

        content_hash = hashlib.sha256(
            hospital_data.encode("utf-8")
        ).hexdigest()

        if record_id is not None:
            connection.execute(
                operation,
                (
                    hospital_data,
                    content_hash,
                    current_time,
                    record_id
                )
            )
        else:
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
                current_time
            ))

        connection.commit()

    finally:
        connection.close()


def get_all_hospitals():
    """Retrieve all saved hospital records."""
    connection = get_connection()

    try:
        rows = connection.execute("""
            SELECT * FROM hospitals
            ORDER BY hospital_name
        """).fetchall()

        return [
            {
                "id": row["id"],
                "hospital_name": row["hospital_name"],
                "hospital_data": json.loads(row["hospital_data"]),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"]
            }
            for row in rows
        ]

    finally:
        connection.close()

