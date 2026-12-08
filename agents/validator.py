
"""
Validation agent for WarangalEye Agent.
Checks hospital data and its source URLs.
"""

from schemas.hospital import Hospital


def validate_hospital(hospital: Hospital, allowed_urls: list[str]):
    """Validate hospital information and its source URLs."""

    errors = []

    # Check hospital name
    if hospital.hospital_name.value == "Not available":
        errors.append("Hospital name is missing.")

    # Check all evidence fields
    evidence_fields = [
        hospital.hospital_name,
        hospital.address,
        hospital.contact_number,
        hospital.working_hours,
        hospital.website,
        hospital.google_maps_link,
        hospital.rating
    ]

    # Include facilities
    evidence_fields.extend(hospital.facilities)

    # Include doctor information
    for doctor in hospital.doctors:
        evidence_fields.extend([
            doctor.name,
            doctor.qualification,
            doctor.specialization,
            doctor.experience,
            doctor.consultation_timings
        ])

    # Validate source URLs
    for field in evidence_fields:
        if field.value != "Not available":
            if not field.source_url:
                errors.append(
                    f"Missing source URL for: {field.value}"
                )
            elif field.source_url not in allowed_urls:
                errors.append(
                    f"Unapproved source URL: {field.source_url}"
                )

    # Check hospital-level source URLs
    for url in hospital.source_urls:
        if url not in allowed_urls:
            errors.append(f"Unapproved hospital source: {url}")

    if errors:
        return {
            "valid": False,
            "errors": errors
        }

    return {
        "valid": True,
        "errors": []
    }
