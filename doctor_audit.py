
"""
WarangalEye Agent - Doctor Database Audit

AUDIT-ONLY MODE:
- Reads all hospital and doctor records.
- Checks missing and incomplete doctor fields.
- Checks duplicate doctor names within each hospital.
- Checks hospital association information.
- Verifies database content hashes.
- Generates a JSON and TXT audit report.
- Does NOT modify the database.
- Does NOT delete or archive any records.
"""

import sqlite3
import json
from pathlib import Path
from datetime import datetime
from collections import Counter

from database.db import calculate_content_hash


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "database" / "warangaleye.db"
REPORT_DIR = BASE_DIR / "reports"

REQUIRED_DOCTOR_FIELDS = [
    "name",
    "specialization",
    "experience",
    "hospital_association",
    "consultation_timings",
]

MISSING_VALUES = {
    "",
    "not available",
    "unknown",
    "none",
    "null",
    "n/a",
}


def get_value(field):
    """Extract the value from a doctor evidence field."""

    if isinstance(field, dict):
        return str(field.get("value", "")).strip()

    if field is None:
        return ""

    return str(field).strip()


def is_missing(field):
    """Check whether a field is empty or marked unavailable."""

    return get_value(field).lower() in MISSING_VALUES


def audit_doctor(doctor):
    """Inspect one doctor record and return audit findings."""

    issues = []

    for field in REQUIRED_DOCTOR_FIELDS:

        if is_missing(doctor.get(field)):
            issues.append(f"Missing or unavailable: {field}")

    source_urls = doctor.get("source_urls", [])

    if not source_urls:
        issues.append("No source URLs recorded")

    if not isinstance(source_urls, list):
        issues.append("Source URLs are not stored as a list")

    association = doctor.get("hospital_association")

    if not is_missing(association):
        association_value = get_value(association)

        if isinstance(association, dict):
            if not association.get("source_url"):
                issues.append(
                    "Hospital association has no source URL"
                )

    return issues


def audit_database():

    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            f"Database not found: {DATABASE_PATH}"
        )

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row

    results = []
    total_hospitals = 0
    total_doctors = 0
    hospitals_with_doctors = 0
    hospitals_with_hash_errors = 0

    try:

        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        hospitals = conn.execute(
            """
            SELECT id, hospital_name, hospital_data, content_hash
            FROM hospitals
            ORDER BY id
            """
        ).fetchall()

        for hospital in hospitals:

            total_hospitals += 1

            hospital_id = hospital["id"]
            hospital_name = hospital["hospital_name"]

            try:
                data = json.loads(hospital["hospital_data"])
            except (json.JSONDecodeError, TypeError):
                results.append({
                    "hospital_id": hospital_id,
                    "hospital_name": hospital_name,
                    "error": "Invalid hospital JSON data",
                })
                continue

            doctors = data.get("doctors", [])
            facilities = data.get("facilities", [])

            if not isinstance(doctors, list):
                doctors = []

            if not isinstance(facilities, list):
                facilities = []

            if doctors:
                hospitals_with_doctors += 1

            hash_valid = (
                hospital["content_hash"]
                == calculate_content_hash(data)
            )

            if not hash_valid:
                hospitals_with_hash_errors += 1

            doctor_results = []

            names = [
                get_value(doctor.get("name")).lower()
                for doctor in doctors
            ]

            name_counts = Counter(names)

            for doctor in doctors:

                total_doctors += 1

                doctor_name = get_value(
                    doctor.get("name")
                ) or "Unnamed doctor"

                issues = audit_doctor(doctor)

                if name_counts[doctor_name.lower()] > 1:
                    issues.append(
                        "Duplicate doctor name within hospital"
                    )

                doctor_results.append({
                    "doctor_name": doctor_name,
                    "issues": issues,
                    "status": (
                        "NEEDS REVIEW" if issues else "COMPLETE"
                    ),
                    "specialization": get_value(
                        doctor.get("specialization")
                    ),
                    "experience": get_value(
                        doctor.get("experience")
                    ),
                    "hospital_association": get_value(
                        doctor.get("hospital_association")
                    ),
                    "consultation_timings": get_value(
                        doctor.get("consultation_timings")
                    ),
                    "source_urls": doctor.get("source_urls", []),
                })

            results.append({
                "hospital_id": hospital_id,
                "hospital_name": hospital_name,
                "doctor_count": len(doctors),
                "facility_count": len(facilities),
                "content_hash_valid": hash_valid,
                "doctors": doctor_results,
            })

    finally:
        conn.close()

    report = {
        "audit_date": datetime.now().isoformat(),
        "mode": "READ_ONLY",
        "database_integrity": integrity,
        "total_hospitals": total_hospitals,
        "total_doctors": total_doctors,
        "hospitals_with_doctors": hospitals_with_doctors,
        "hospitals_with_hash_errors": hospitals_with_hash_errors,
        "hospitals": results,
        "database_modified": False,
    }

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    json_path = REPORT_DIR / f"doctor_audit_{timestamp}.json"
    txt_path = REPORT_DIR / f"doctor_audit_{timestamp}.txt"

    json_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    lines = [
        "WARANGALEYE AGENT - DOCTOR AUDIT REPORT",
        "=" * 55,
        f"Audit mode: READ ONLY",
        f"Database integrity: {integrity}",
        f"Total hospitals: {total_hospitals}",
        f"Total doctors: {total_doctors}",
        f"Hospitals with doctors: {hospitals_with_doctors}",
        f"Hospitals with hash errors: {hospitals_with_hash_errors}",
        "",
    ]

    for hospital in results:

        lines.append(
            f"\nHospital: {hospital['hospital_name']}"
        )

        if "error" in hospital:
            lines.append(f"ERROR: {hospital['error']}")
            continue

        lines.append(
            f"Doctors: {hospital['doctor_count']}"
        )

        lines.append(
            f"Facilities: {hospital['facility_count']}"
        )

        lines.append(
            f"Content hash valid: {hospital['content_hash_valid']}"
        )

        for doctor in hospital["doctors"]:

            lines.append(
                f"\n  Doctor: {doctor['doctor_name']}"
            )

            lines.append(
                f"  Status: {doctor['status']}"
            )

            for issue in doctor["issues"]:
                lines.append(f"  - {issue}")

    txt_path.write_text(
        "\n".join(lines),
        encoding="utf-8",
    )

    print("\n========== DOCTOR AUDIT COMPLETED ==========")
    print("Mode: READ ONLY")
    print("Database integrity:", integrity)
    print("Total hospitals:", total_hospitals)
    print("Total doctors:", total_doctors)
    print("Hospitals with doctors:", hospitals_with_doctors)
    print("Hospitals with hash errors:", hospitals_with_hash_errors)
    print("\nJSON report:", json_path)
    print("Text report:", txt_path)
    print("\nDatabase modified: NO")


if __name__ == "__main__":
    audit_database()
