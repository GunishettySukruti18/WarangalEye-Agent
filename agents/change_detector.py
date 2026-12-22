
"""
Change detection agent for WarangalEye Agent.
Compares actual hospital information with previously saved data.
"""

from database.db import canonical_hospital_key, get_all_hospitals
from schemas.doctor import Doctor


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


def normalize_doctors(doctors):
    """Compare only current doctor fields, ignoring legacy JSON keys."""

    normalized_doctors = [
        Doctor.model_validate(doctor).model_dump(mode="json")
        for doctor in doctors
    ]
    normalized_doctors.sort(
        key=lambda doctor: (
            doctor.get("name", {}).get("value", "").casefold()
        )
    )
    return normalize_data(normalized_doctors)


def _is_missing(value):
    if isinstance(value, dict):
        value = value.get("value")
    return (
        value is None
        or not str(value).strip()
        or str(value).strip().casefold() == "not available"
    )


def _doctor_changes(previous_doctors, current_doctors):
    previous_by_name = {
        Doctor.model_validate(doctor).name.value.strip().casefold(): doctor
        for doctor in previous_doctors
    }
    comparable_previous = []
    comparable_current = []
    fields = (
        "name",
        "specialization",
        "experience",
        "consultation_timings",
        "hospital_association",
    )

    for current in current_doctors:
        current_data = Doctor.model_validate(current).model_dump(mode="json")
        name = current_data["name"]["value"].strip().casefold()
        previous = previous_by_name.get(name)
        if previous is None:
            comparable_current.append(current_data)
            continue

        previous_data = Doctor.model_validate(previous).model_dump(mode="json")
        for field in fields:
            if _is_missing(current_data.get(field)):
                current_data[field] = previous_data[field]

        comparable_previous.append(previous_data)
        comparable_current.append(current_data)

    return normalize_doctors(comparable_previous) != normalize_doctors(
        comparable_current
    )



def detect_hospital_changes(hospital):
    """Compare a hospital with its previously saved record."""

    current_data = hospital.model_dump(mode="json")
    incoming_key = canonical_hospital_key(hospital.hospital_name.value)

    saved_hospitals = get_all_hospitals()

    previous_record = None

    for record in saved_hospitals:
        if canonical_hospital_key(record["hospital_name"]) == incoming_key:
            candidate = record.get("hospital_data")
            previous_record = candidate if isinstance(candidate, dict) else None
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
        "facilities",
    ]

    for field in fields_to_compare:
        old_value = normalize_data(previous_record.get(field))
        new_value = normalize_data(current_data.get(field))

        if field == "facilities":
            if not isinstance(new_value, list):
                continue
            if not isinstance(old_value, list):
                old_value = []
            old_value = [
                item for item in old_value
                if not _is_missing(item)
            ]
            new_value = [
                item for item in new_value
                if not _is_missing(item)
            ]
            if not new_value:
                continue
        elif _is_missing(new_value):
            continue

        if old_value != new_value:
            changes.append(
                f"{field.replace('_', ' ').title()} updated."
            )

    # Compare doctors only when today's extraction found doctors.
    current_doctors = current_data.get("doctors", [])

    if current_doctors:
        if _doctor_changes(
            previous_record.get("doctors", []),
            current_doctors,
        ):
            changes.append("Doctors updated.")

    status = "UPDATED" if changes else "NO CHANGE"

    return {
        "status": status,
        "hospital_name": hospital.hospital_name.value,
        "changes": changes
    }
