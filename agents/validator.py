
"""
Validation agent for WarangalEye Agent.
Checks hospital and doctor data against their respective source URLs.
"""

from schemas.hospital import Hospital


def validate_hospital(
    hospital: Hospital,
    hospital_urls: list[str],
    doctor_urls: list[str] | None = None
):
    """Validate hospital and doctor evidence against separate sources."""

    if doctor_urls is None:
        doctor_urls = []

    errors = []

    # Check hospital name
    if hospital.hospital_name.value == "Not available":
        errors.append("Hospital name is missing.")

    # Hospital-level evidence
    hospital_fields = [
        hospital.hospital_name,
        hospital.address,
        hospital.contact_number,
        hospital.working_hours,
        hospital.website,
        hospital.google_maps_link,
        hospital.rating
    ]

    hospital_fields.extend(hospital.facilities)

    for field in hospital_fields:
        if field.value == "Not available":
            continue

        if not field.source_url:
            errors.append(
                f"Missing source URL for hospital information: {field.value}"
            )
        elif field.source_url not in hospital_urls:
            errors.append(
                f"Unapproved hospital source URL: {field.source_url}"
            )

    # Doctor-level evidence
    for doctor in hospital.doctors:
        doctor_fields = [
            doctor.name,
            doctor.qualification,
            doctor.specialization,
            doctor.experience,
            doctor.consultation_timings
        ]

        for field in doctor_fields:
            if field.value == "Not available":
                continue

            if not field.source_url:
                errors.append(
                    f"Missing source URL for doctor information: {field.value}"
                )
            elif field.source_url not in doctor_urls:
                errors.append(
                    f"Unapproved doctor source URL: {field.source_url}"
                )

    # Check hospital-level source URLs
    for url in hospital.source_urls:
        if url not in hospital_urls:
            errors.append(
                f"Unapproved hospital source: {url}"
            )

    return {
        "valid": len(errors) == 0,
        "errors": errors
    }
