"""
Validation agent for WarangalEye Agent.

Checks hospital evidence against hospital research results and doctor evidence
against the exact official Warangal branch page approved for that hospital.
"""

import re
from urllib.parse import urlsplit, urlunsplit

from schemas.hospital import Hospital


# Explicit aliases only. Add an alias only when it is a known name for the
# same hospital. Do not use partial-token matching here.
APPROVED_DOCTOR_BRANCH_URLS = {
    "centre for sight": {
        "https://www.centreforsight.net/eye-hospitals-in-india/warangal",
        "https://www.centreforsight.net/eye-hospitals-india/warangal",
    },
    "centre for sight warangal": {
        "https://www.centreforsight.net/eye-hospitals-in-india/warangal",
        "https://www.centreforsight.net/eye-hospitals-india/warangal",
    },
    "medivision": {
        "https://www.medivisioneyecare.com/eye-hospital-in-warangal",
    },
    "medivision eye care": {
        "https://www.medivisioneyecare.com/eye-hospital-in-warangal",
    },
    "medivision eye care warangal": {
        "https://www.medivisioneyecare.com/eye-hospital-in-warangal",
    },
    "sharat maxivision": {
        "https://www.maxivisioneyehospital.com/branches/warangal",
    },
    "sharat maxivision warangal": {
        "https://www.maxivisioneyehospital.com/branches/warangal",
    },
}


def _normalize_url(url: str | None) -> str | None:
    """Normalize a URL for comparison without changing its destination."""
    if not url or not isinstance(url, str):
        return None

    try:
        parts = urlsplit(url.strip())
        if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
            return None
        path = parts.path.rstrip("/")
        return urlunsplit(
            (parts.scheme.lower(), parts.netloc.lower(), path, "", "")
        )
    except ValueError:
        return None


def _normalize_name(value: str | None) -> str:
    """Normalize a name for exact alias lookup."""
    if not isinstance(value, str):
        return ""
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _association_matches_hospital(
    association: str,
    hospital_name: str,
) -> bool:
    """Require the association to identify the same hospital and Warangal."""
    association_norm = _normalize_name(association)
    hospital_norm = _normalize_name(hospital_name)

    if not association_norm or not hospital_norm:
        return False

    # The association must include the hospital's meaningful brand tokens.
    generic = {
        "hospital", "eye", "eyes", "clinic", "centre", "center",
        "warangal", "branch", "telangana", "the",
    }
    hospital_tokens = set(hospital_norm.split()) - generic
    association_tokens = set(association_norm.split()) - generic

    if not hospital_tokens or not hospital_tokens.issubset(association_tokens):
        return False

    # These approved roster URLs all refer to Warangal. Require the association
    # text itself to identify Warangal, not merely the hospital brand.
    return "warangal" in association_norm.split()


def _approved_branch_urls(hospital_name: str) -> set[str]:
    """Return URLs for an exact, explicitly configured hospital-name alias."""
    alias = _normalize_name(hospital_name)
    urls = APPROVED_DOCTOR_BRANCH_URLS.get(alias, set())

    return {
        normalized
        for url in urls
        if (normalized := _normalize_url(url)) is not None
    }


def validate_hospital(
    hospital: Hospital,
    hospital_urls: list[str],
    doctor_urls: list[str] | None = None,
):
    """Validate hospital and doctor evidence against approved source URLs."""
    doctor_urls = doctor_urls or []
    errors: list[str] = []

    approved_hospital_urls = {
        normalized
        for url in hospital_urls
        if (normalized := _normalize_url(url)) is not None
    }
    researched_doctor_urls = {
        normalized
        for url in doctor_urls
        if (normalized := _normalize_url(url)) is not None
    }

    hospital_name = hospital.hospital_name.value
    if hospital_name == "Not available":
        errors.append("Hospital name is missing.")

    hospital_fields = [
        hospital.hospital_name,
        hospital.address,
        hospital.contact_number,
        hospital.working_hours,
        hospital.website,
        hospital.google_maps_link,
        hospital.rating,
        *hospital.facilities,
    ]

    for field in hospital_fields:
        if field.value == "Not available":
            continue

        source = _normalize_url(field.source_url)
        if not source:
            errors.append(
                f"Missing or invalid source URL for hospital information: {field.value}"
            )
        elif source not in approved_hospital_urls:
            errors.append(f"Unapproved hospital source URL: {field.source_url}")

    official_branch_urls = _approved_branch_urls(hospital_name)
    approved_doctor_sources = researched_doctor_urls.intersection(
        official_branch_urls
    )

    if hospital.doctors and not official_branch_urls:
        errors.append(
            f"No approved official Warangal branch source is configured for: {hospital_name}"
        )

    if hospital.doctors and not approved_doctor_sources:
        errors.append(
            f"No approved official branch page was present in doctor research results for: {hospital_name}"
        )

    for doctor in hospital.doctors:
        doctor_fields = [
            doctor.name,
            doctor.qualification,
            doctor.specialization,
            doctor.experience,
            doctor.consultation_timings,
            doctor.hospital_association,
        ]

        for field in doctor_fields:
            if field.value == "Not available":
                continue

            source = _normalize_url(field.source_url)
            if not source:
                errors.append(
                    f"Missing or invalid source URL for doctor information: {field.value}"
                )
            elif source not in approved_doctor_sources:
                errors.append(
                    f"Unapproved official branch source for doctor information: {field.source_url}"
                )

        for url in doctor.source_urls:
            source = _normalize_url(url)
            if not source or source not in approved_doctor_sources:
                errors.append(f"Unapproved doctor source: {url}")

        association = doctor.hospital_association.value
        if association == "Not available":
            errors.append(
                f"Doctor association is not confirmed for: {doctor.name.value}"
            )
        elif not _association_matches_hospital(association, hospital_name):
            errors.append(
                f"Doctor association does not match the Warangal branch of "
                f"{hospital_name}: {association}"
            )

    for url in hospital.source_urls:
        source = _normalize_url(url)
        if not source or source not in approved_hospital_urls:
            errors.append(f"Unapproved hospital source: {url}")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
    }
