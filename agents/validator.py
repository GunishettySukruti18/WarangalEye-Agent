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
    "centre for sight at kakathiya eye hospital warangal": {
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
    "medivision warangal": {
        "https://www.medivisioneyecare.com/eye-hospital-in-warangal",
    },
    "sharat maxivision": {
        "https://www.maxivisioneyehospital.com/branches/warangal",
    },
    "sharat maxivision warangal": {
        "https://www.maxivisioneyehospital.com/branches/warangal",
    },
    "sharat maxivision super speciality eye hospitals": {
        "https://www.maxivisioneyehospital.com/branches/warangal",
    },
    "vasan eye care hospital": {
        "https://vasaneye.com/eye-hospital/warangal",
    },
}

TRUSTED_DOCTOR_SOURCE_DOMAINS = {
    "lybrate.com",
    "practo.com",
    "apollo247.com",
}

APPROVED_BRANCH_ASSOCIATIONS = {
    "centre for sight": "Centre For Sight, Warangal",
    "centre for sight warangal": "Centre For Sight, Warangal",
    "centre for sight at kakathiya eye hospital warangal":
        "Centre For Sight at Kakathiya Eye Hospital, Warangal",
    "medivision": "MediVision Warangal",
    "medivision warangal": "MediVision Warangal",
    "medivision eye care": "MediVision Warangal",
    "medivision eye care warangal": "MediVision Warangal",
    "sharat maxivision": "Sharat Maxivision, Warangal",
    "sharat maxivision warangal": "Sharat Maxivision, Warangal",
    "sharat maxivision super speciality eye hospitals":
        "Sharat Maxivision, Warangal",
    "vasan eye care hospital": "Vasan Eye Care Warangal",
}


def _normalize_url(url: str | None) -> str | None:
    """Normalize a URL for comparison without changing its destination."""
    if not url or not isinstance(url, str):
        return None

    try:
        parts = urlsplit(url.strip())
        if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
            return None
        netloc = parts.netloc.lower()
        if netloc.startswith("www."):
            netloc = netloc[4:]
        path = parts.path.rstrip("/")
        return urlunsplit(
            (parts.scheme.lower(), netloc, path, "", "")
        )
    except ValueError:
        return None


def _normalize_name(value: str | None) -> str:
    """Normalize a name for exact alias lookup."""
    if not isinstance(value, str):
        return ""
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def normalize_phone_number(value: str | None) -> str:
    """Return a normalized Indian/local phone value, or an empty string."""

    if not isinstance(value, str):
        return ""

    digits = re.sub(r"\D", "", value)
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]

    if len(digits) not in {10, 11}:
        return ""
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10 or digits[0] not in "6789":
        return ""

    return digits


def is_valid_phone(value: str | None) -> bool:
    return bool(normalize_phone_number(value))


def is_valid_http_url(value: str | None) -> bool:
    return _normalize_url(value) is not None


def is_valid_consultation_timing(value: str | None) -> bool:
    """Reject empty, implausible, and non-timing text."""

    if not isinstance(value, str):
        return False

    text = value.strip().lower()
    if not text or text == "not available":
        return False

    return bool(re.search(
        r"\b(?:am|pm|morning|afternoon|evening|monday|tuesday|"
        r"wednesday|thursday|friday|saturday|sunday)\b",
        text,
    ))


def _association_matches_hospital(
    association: str,
    hospital_name: str,
    association_source_url: str | None = None,
) -> bool:
    """Require the association to identify the same hospital and Warangal."""
    association_norm = _normalize_name(association)
    hospital_norm = _normalize_name(hospital_name)

    if not association_norm or not hospital_norm:
        return False
    expected_association = APPROVED_BRANCH_ASSOCIATIONS.get(hospital_norm)
    if expected_association:
        return association_norm == _normalize_name(expected_association)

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
    if "warangal" in association_norm.split():
        return True
    if association_norm != hospital_norm or not association_source_url:
        return False
    source = _normalize_url(association_source_url)
    return bool(source and "warangal" in urlsplit(source).path.casefold())


def _approved_branch_urls(hospital_name: str) -> set[str]:
    """Return URLs for an exact, explicitly configured hospital-name alias."""
    alias = _normalize_name(hospital_name)
    urls = APPROVED_DOCTOR_BRANCH_URLS.get(alias, set())

    return {
        normalized
        for url in urls
        if (normalized := _normalize_url(url)) is not None
    }


def _approved_doctor_profile_urls(
    hospital_name: str,
    doctor_urls: set[str],
) -> set[str]:
    """Allow only CFS profile pages linked to the known Warangal roster."""
    if _normalize_name(hospital_name) not in {
        "centre for sight",
        "centre for sight warangal",
        "centre for sight at kakathiya eye hospital warangal",
    }:
        return set()
    return {
        url
        for url in doctor_urls
        if (
            (parts := urlsplit(url)).hostname in {
                "centreforsight.net",
                "www.centreforsight.net",
            }
            and parts.path.lower().startswith("/doctor/")
            and len(parts.path) > len("/doctor/")
        )
    }


def _is_trusted_doctor_source(url: str | None) -> bool:
    normalized = _normalize_url(url)
    if not normalized:
        return False
    host = (urlsplit(normalized).hostname or "").lower()
    return any(
        host == domain or host.endswith("." + domain)
        for domain in TRUSTED_DOCTOR_SOURCE_DOMAINS
    )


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

    if (
        hospital.contact_number.value != "Not available"
        and not is_valid_phone(hospital.contact_number.value)
    ):
        errors.append(
            f"Invalid hospital phone number: {hospital.contact_number.value}"
        )

    for field_name in ("website",):
        field = getattr(hospital, field_name)
        if field.value != "Not available" and not is_valid_http_url(field.value):
            errors.append(f"Invalid {field_name.replace('_', ' ')} URL: {field.value}")

    official_branch_urls = _approved_branch_urls(hospital_name)
    approved_doctor_branches = researched_doctor_urls.intersection(
        official_branch_urls
    )
    approved_doctor_profiles = _approved_doctor_profile_urls(
        hospital_name,
        researched_doctor_urls,
    )
    trusted_doctor_sources = {
        url
        for url in researched_doctor_urls
        if _is_trusted_doctor_source(url)
    }
    if official_branch_urls:
        trusted_doctor_sources = set()
    approved_doctor_sources = (
        approved_doctor_branches
        | approved_doctor_profiles
        | trusted_doctor_sources
    )

    for doctor in hospital.doctors:
        doctor_fields = [
            field
            for field in (
                doctor.name,
                doctor.specialization,
                doctor.experience,
                doctor.consultation_timings,
                doctor.hospital_association,
            )
            if field is not None
        ]

        for field in doctor_fields:
            if field.value == "Not available":
                continue

            source = _normalize_url(field.source_url)
            allowed_sources = (
                (
                    approved_doctor_branches
                    if official_branch_urls
                    else trusted_doctor_sources
                )
                if field is doctor.hospital_association
                else (
                    approved_doctor_sources
                    if official_branch_urls
                    else trusted_doctor_sources
                )
            )
            if not source:
                errors.append(
                    f"Missing or invalid source URL for doctor information: {field.value}"
                )
            elif source not in allowed_sources:
                errors.append(
                    f"Unapproved official branch source for doctor information: {field.source_url}"
                )

        if doctor.consultation_timings is not None:
            timings = doctor.consultation_timings.value
            if (
                timings != "Not available"
                and not is_valid_consultation_timing(timings)
            ):
                errors.append(
                    f"Invalid consultation timings for {doctor.name.value}: {timings}"
                )

        has_branch_evidence = any(
            _normalize_url(url) in approved_doctor_branches
            for url in doctor.source_urls
        )
        has_reliable_listing_evidence = (
            not official_branch_urls
            and any(
                _normalize_url(url) in trusted_doctor_sources
                for url in doctor.source_urls
            )
        )
        if not has_branch_evidence and not has_reliable_listing_evidence:
            errors.append(
                f"Doctor has no approved association evidence: {doctor.name.value}"
            )

        for url in doctor.source_urls:
            source = _normalize_url(url)
            allowed_sources = (
                approved_doctor_sources
                if official_branch_urls
                else trusted_doctor_sources
            )
            if not source or source not in allowed_sources:
                errors.append(f"Unapproved doctor source: {url}")

        association = doctor.hospital_association.value
        if association == "Not available":
            errors.append(
                f"Doctor association is not confirmed for: {doctor.name.value}"
            )
        elif not _association_matches_hospital(
            association,
            hospital_name,
            doctor.hospital_association.source_url,
        ):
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
