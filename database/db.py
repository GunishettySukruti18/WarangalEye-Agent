
"""
SQLite database management for WarangalEye Agent.
"""

import sqlite3
import json
from datetime import datetime
from config.settings import DATABASE_PATH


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
    """Insert a new hospital or update an existing hospital."""
    import hashlib

    connection = get_connection()

    try:
        hospital_data = hospital.model_dump_json()
        hospital_name = hospital.hospital_name.value

        current_time = datetime.now().astimezone().isoformat()

        # Generate a hash to identify changes in hospital information.
        content_hash = hashlib.sha256(
            hospital_data.encode("utf-8")
        ).hexdigest()

        # Check whether this hospital already exists.
        existing = connection.execute("""
            SELECT id FROM hospitals
            WHERE LOWER(TRIM(hospital_name)) = LOWER(TRIM(?))
        """, (hospital_name,)).fetchone()

        if existing:
            # Update the existing hospital.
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
                existing["id"]
            ))

            print(f"Updated existing hospital: {hospital_name}")

        else:
            # Insert a new hospital.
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

            print(f"Saved new hospital: {hospital_name}")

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

