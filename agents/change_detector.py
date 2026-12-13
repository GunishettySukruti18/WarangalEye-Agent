
"""
Change detection agent for WarangalEye Agent.
Compares actual hospital information with previously saved data.
"""

from database.db import get_all_hospitals


def normalize_data(data):
    """Remove source metadata and retain actual information values."""

    if isinstance(data, dict):
        if "value" in data:
            return data["value"]

        return {
            key: normalize_data(value)
            for key, value in data.items()
            if key not in ["source_url", "confidence"]
        }

    if isinstance(data, list):
        return [normalize_data(item) for item in data]

    return data



def detect_hospital_changes(hospital):
    """Compare a hospital with its previously saved record."""

    current_data = hospital.model_dump(mode="json")
    hospital_name = hospital.hospital_name.value.strip().lower()

    saved_hospitals = get_all_hospitals()

    previous_record = None

    for record in saved_hospitals:
        if record["hospital_name"].strip().lower() == hospital_name:
            previous_record = record["hospital_data"]
            break

    if previous_record is None:
        return {
            "status": "NEW",
            "hospital_name": hospital.hospital_name.value,
            "changes": ["New hospital discovered."]
        }

    changes = []

    fields_to_compare = [
        "address",
        "contact_number",
        "working_hours",
        "website",
        "google_maps_link",
        "rating",
        "facilities",
    ]

    for field in fields_to_compare:
        old_value = normalize_data(previous_record.get(field))
        new_value = normalize_data(current_data.get(field))

        if old_value != new_value:
            changes.append(
                f"{field.replace('_', ' ').title()} updated."
            )

    # Compare doctors only when today's extraction found doctors.
    current_doctors = current_data.get("doctors", [])

    if current_doctors:
        old_doctors = normalize_data(
            previous_record.get("doctors", [])
        )
        new_doctors = normalize_data(current_doctors)

        if old_doctors != new_doctors:
            changes.append("Doctors updated.")

    status = "UPDATED" if changes else "NO CHANGE"

    return {
        "status": status,
        "hospital_name": hospital.hospital_name.value,
        "changes": changes
    }
