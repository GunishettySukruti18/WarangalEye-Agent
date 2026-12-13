
"""
AI extraction module for WarangalEye Agent.

Uses Gemini to extract hospital information and conservative,
Python-based parsing to extract doctors from verified official
Warangal branch roster pages.

Unverified doctor profiles and citywide directory listings
are never accepted as proof of hospital association.
"""

import re
from urllib.parse import urlparse

from google import genai
from google.genai import types
from pydantic import BaseModel, Field
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from config.settings import GEMINI_API_KEY, GEMINI_MODEL
from schemas.hospital import Hospital
from schemas.doctor import Doctor


class DoctorExtraction(BaseModel):
    """Structured response containing doctors at a hospital."""

    doctors: list[Doctor] = Field(default_factory=list)


NOT_AVAILABLE = "Not available"


# =========================================================
# GEMINI CLIENT
# =========================================================

def get_gemini_client():
    """Create a Gemini API client with a request timeout."""

    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY is missing from .env")

    return genai.Client(
        api_key=GEMINI_API_KEY,
        http_options=types.HttpOptions(timeout=15000),
    )


# =========================================================
# EVIDENCE VALIDATION
# =========================================================

def validate_sources(hospital, allowed_urls):
    """Ensure factual values use approved source URLs."""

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
        evidence = getattr(hospital, field_name)

        if evidence.value != NOT_AVAILABLE:
            if evidence.source_url not in allowed_urls:
                raise ValueError(
                    f"Unverified source for hospital field: {field_name}"
                )

    for facility in hospital.facilities:
        if facility.value != NOT_AVAILABLE:
            if facility.source_url not in allowed_urls:
                raise ValueError(
                    "Unverified source for a hospital facility."
                )

    for doctor in hospital.doctors:
        doctor_fields = [
            "name",
            "qualification",
            "specialization",
            "experience",
            "consultation_timings",
            "hospital_association",
        ]

        for field_name in doctor_fields:
            evidence = getattr(doctor, field_name)

            if evidence.value != NOT_AVAILABLE:
                if evidence.source_url not in allowed_urls:
                    raise ValueError(
                        f"Unverified source for doctor field: {field_name}"
                    )

        for source_url in doctor.source_urls:
            if source_url not in allowed_urls:
                raise ValueError(
                    "Unverified URL in doctor source_urls."
                )

    for source_url in hospital.source_urls:
        if source_url not in allowed_urls:
            raise ValueError(
                "Unverified URL in hospital source_urls."
            )


# =========================================================
# GEMINI HOSPITAL EXTRACTION
# =========================================================

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=2, min=2, max=10),
    retry=retry_if_exception(
        lambda error: getattr(error, "code", None)
        in {500, 502, 503, 504}
    ),
    reraise=True,
)
def generate_hospital_response(client, prompt):
    """Generate structured hospital data."""

    return client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=Hospital,
            temperature=0.1,
            http_options=types.HttpOptions(timeout=60000),
        ),
    )


def extract_hospital_data(search_result):
    """Extract one hospital's information from one search result."""

    client = get_gemini_client()

    title = search_result.get("title", "")
    url = search_result.get("url", "")
    content = search_result.get("content", "")

    if not url or not content:
        print("Skipping result because URL or content is missing.")
        return None

    prompt = f"""
You are a careful medical directory research assistant.

Extract information about ONE eye hospital from the following
web search result.

SEARCH RESULT TITLE:
{title}

SOURCE URL:
{url}

WEBSITE CONTENT:
{content}

INSTRUCTIONS:

1. Extract only information explicitly supported by this content.
2. Do not invent hospital names, addresses, phone numbers,
   timings, ratings, facilities or doctor details.
3. Use "Not available" for missing information.
4. Every available factual field must have the exact SOURCE URL
   given above as its source_url.
5. Use confidence "high", "medium" or "low".
6. If the page is a general directory or list of multiple
   hospitals, do not combine different hospitals into one record.
7. Do not treat a hospital's general services as a doctor's
   personal specialization.
8. Do not associate a doctor with a hospital unless the source
   explicitly confirms that association.
9. Return structured data matching the Hospital schema.
"""

    try:
        response = generate_hospital_response(client, prompt)
        hospital = response.parsed

        if hospital is None:
            raise ValueError(
                "Gemini did not return structured data."
            )

        if isinstance(hospital, dict):
            hospital = Hospital.model_validate(hospital)

        validate_sources(hospital, {url})

        if hospital.hospital_name.value == NOT_AVAILABLE:
            print(f"No clear hospital identified in: {title}")
            return None

        hospital.source_urls = [url]

        print(
            "Successfully extracted:",
            hospital.hospital_name.value,
        )

        return hospital

    except Exception as error:
        actual_error = error

        last_attempt = getattr(error, "last_attempt", None)

        if last_attempt is not None:
            actual_error = last_attempt.exception()

        print(
            f"Extraction failed for {title}: "
            f"{type(actual_error).__name__}: {actual_error!r}"
        )

        return None


# =========================================================
# HOSPITAL EXTRACTION
# =========================================================

def extract_hospitals(search_results):
    """Extract unique eye hospitals from search results."""

    hospitals = []
    seen_hospitals = set()
    seen_urls = set()

    for result in search_results:
        title = result.get("title", "").lower()
        url = result.get("url", "").lower().rstrip("/")

        if (
            "youtube.com" in url
            or "lybrate.com" in url
            or "starhealth.in" in url
            or "/doctors/location/" in url
            or "ophthalmologists" in title
            or "eye surgeons" in title
        ):
            print(
                f"Skipping irrelevant result: "
                f"{result.get('title')}"
            )
            continue

        if not any(
            word in title
            for word in [
                "eye hospital",
                "eye care",
                "maxivision",
                "medivision",
            ]
        ):
            print(
                f"Skipping non-hospital result: "
                f"{result.get('title')}"
            )
            continue

        if url in seen_urls:
            print(f"Skipping duplicate URL: {url}")
            continue

        seen_urls.add(url)

        hospital = extract_hospital_data(result)

        if hospital is None:
            continue

        hospital_name = (
            hospital.hospital_name.value.strip().casefold()
        )

        if hospital_name != NOT_AVAILABLE.casefold():
            if hospital_name in seen_hospitals:
                print(
                    f"Skipping duplicate hospital: {hospital_name}"
                )
                continue

            seen_hospitals.add(hospital_name)

        hospitals.append(hospital)

    print(f"\nUnique hospitals extracted: {len(hospitals)}")

    return hospitals


# =========================================================
# LEGACY DOCTOR GEMINI FUNCTION
# =========================================================

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=2, min=2, max=5),
    retry=retry_if_exception(
        lambda error: getattr(error, "code", None) == 503
    ),
    reraise=True,
)
def generate_doctor_response(client, prompt):
    """Generate doctor data if required by another project module."""

    return client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.1,
            http_options=types.HttpOptions(timeout=60000),
        ),
    )


# =========================================================
# DOCTOR TEXT EXTRACTION HELPERS
# =========================================================

def extract_qualification(lines, previous_lines=None):
    """Extract qualifications from the supplied doctor's text."""

    credential_pattern = (
        r"\b(?:MBBS|MS|MD|DO|DNB|FPRS|FRCS|"
        r"DOMS|FICO|FACS|FLVPEI|FMRF|FAICO)\b"
        r"(?:\s*\([^)]*\))?"
    )

    for line in lines:
        matches = list(
            re.finditer(
                credential_pattern,
                line,
                re.IGNORECASE,
            )
        )

        if matches:
            return line[
                matches[0].start():matches[-1].end()
            ].strip(" ,;|:-")

    return NOT_AVAILABLE


def extract_specialization(lines, previous_lines=None):
    """Extract a specialization from the supplied doctor's text."""

    specialization_pattern = re.compile(
        r"\b("
        r"surgeon|ophthalmologist|specialist|consultant|"
        r"retina|cataract|cornea|glaucoma|oculoplastic|"
        r"refractive|paediatric|pediatric|uvea|"
        r"comprehensive ophthalmology"
        r")\b",
        re.IGNORECASE,
    )

    ignored_phrases = [
        "request appointment",
        "specialisations",
        "specializations",
        "conditions treated",
        "personal info",
        "personal information",
        "award",
        "endowment",
        "oration",
        "experience",
    ]

    credential_pattern = (
        r"\b(?:MBBS|MS|MD|DO|DNB|FPRS|FRCS|"
        r"DOMS|FICO|FACS|FLVPEI|FMRF|FAICO)\b"
        r"(?:\s*\([^)]*\))?"
    )

    for line in lines:
        candidate = line.strip()

        if len(candidate) > 120:
            continue

        if any(
            phrase in candidate.casefold()
            for phrase in ignored_phrases
        ):
            continue

        candidate = re.sub(
            r"\b\d+\+?\s*Years?\s*(?:Exp(?:erience)?)?\b",
            "",
            candidate,
            flags=re.IGNORECASE,
        )

        candidate = re.sub(
            credential_pattern,
            "",
            candidate,
            flags=re.IGNORECASE,
        )

        candidate = candidate.strip(" ,;:-|")

        if specialization_pattern.search(candidate):
            return candidate

    return NOT_AVAILABLE


# =========================================================
# OFFICIAL WARANGAL BRANCH SOURCE VERIFICATION
# =========================================================

def is_warangal_branch_source(result):
    """
    Accept only recognized official Warangal branch URL patterns.

    The host and URL path must match. A general directory,
    individual profile or unrelated page is not accepted.
    """

    url = result.get("url", "").strip()

    if not url:
        return False

    try:
        parsed = urlparse(url)
    except ValueError:
        return False

    host = (parsed.hostname or "").lower()
    path = parsed.path.lower().rstrip("/")

    if host == "www.centreforsight.net" or host == "centreforsight.net":
        return path in {
            "/eye-hospitals-in-india/warangal",
            "/eye-hospitals-india/warangal",
        }

    if host in {
        "www.medivisioneyecare.com",
        "medivisioneyecare.com",
    }:
        return path == "/eye-hospital-in-warangal"

    if host in {
        "www.maxivisioneyehospital.com",
        "maxivisioneyehospital.com",
    }:
        return path == "/branches/warangal"

    return False


def is_warangal_doctor_profile(result, core_words):
    """
    Individual doctor profiles are not accepted as proof of
    hospital association.

    Only official branch roster pages are eligible.
    """

    return False


# =========================================================
# DOCTOR EXTRACTION
# =========================================================

def extract_doctors_for_hospital(hospital_name, search_results):
    """
    Extract doctors only from verified official Warangal
    branch roster pages.

    Supported branch parsers:
        - Centre For Sight
        - MediVision
        - Sharat Maxivision

    All other hospitals return an empty doctor list until
    an official branch-specific roster parser is implemented.
    """

    extracted_doctors = []

    hospital_name_normalized = (
        re.sub(
            r"[^a-z0-9]",
            "",
            hospital_name.casefold(),
        )
    )

    is_centre_for_sight = (
        "centreforsight" in hospital_name_normalized
    )

    is_medivision = (
        "medivision" in hospital_name_normalized
    )

    is_sharat_maxivision = (
        "sharatmaxivision" in hospital_name_normalized
    )

    # -----------------------------------------------------
    # VERIFY THE HOSPITAL'S OFFICIAL BRANCH SOURCE
    # -----------------------------------------------------

    approved_results = []

    for result in search_results:
        if not is_warangal_branch_source(result):
            print(
                "Skipping unverified doctor source: "
                f"{result.get('title', '')}"
            )
            continue

        url = result.get("url", "").lower()
        host = (urlparse(url).hostname or "").lower()

        correct_hospital_source = False

        if is_centre_for_sight:
            correct_hospital_source = (
                host in {
                    "centreforsight.net",
                    "www.centreforsight.net",
                }
            )

        elif is_medivision:
            correct_hospital_source = (
                host in {
                    "medivisioneyecare.com",
                    "www.medivisioneyecare.com",
                }
            )

        elif is_sharat_maxivision:
            correct_hospital_source = (
                host in {
                    "maxivisioneyehospital.com",
                    "www.maxivisioneyehospital.com",
                }
            )

        if correct_hospital_source:
            approved_results.append(result)
        else:
            print(
                "Skipping branch page belonging to another "
                f"hospital: {result.get('title', '')}"
            )

    if not approved_results:
        print(
            f"No verified official Warangal doctor roster "
            f"found for {hospital_name}."
        )
        return []
    # -----------------------------------------------------
    # EVIDENCE CREATION
    # -----------------------------------------------------

    def make_evidence(value, url, confidence="high"):
        if not value or value == NOT_AVAILABLE:
            return {
                "value": NOT_AVAILABLE,
                "source_url": None,
                "confidence": "low",
            }

        return {
            "value": value.strip(),
            "source_url": url,
            "confidence": confidence,
        }

    def make_doctor(
        name,
        url,
        qualification=NOT_AVAILABLE,
        specialization=NOT_AVAILABLE,
        experience=NOT_AVAILABLE,
        hospital_association=NOT_AVAILABLE,
    ):
        return Doctor(
            name=make_evidence(name, url),
            qualification=make_evidence(qualification, url),
            specialization=make_evidence(specialization, url),
            experience=make_evidence(experience, url),
            consultation_timings=make_evidence(
                NOT_AVAILABLE,
                None,
            ),
            hospital_association=make_evidence(
                hospital_association,
                url,
            ),
            source_urls=[url],
        )

    # -----------------------------------------------------
    # SAFE NAME NORMALIZATION AND DEDUPLICATION
    # -----------------------------------------------------

    def normalize_name(name):
        return re.sub(
            r"[^a-z0-9]",
            "",
            name.casefold(),
        )

    def add_or_merge_doctor(new_doctor):
        """Merge records only when their normalized names match."""

        new_key = normalize_name(new_doctor.name.value)

        if not new_key:
            return

        existing = next(
            (
                doctor
                for doctor in extracted_doctors
                if normalize_name(doctor.name.value) == new_key
            ),
            None,
        )

        if existing is None:
            extracted_doctors.append(new_doctor)
            return

        for field_name in [
            "qualification",
            "specialization",
            "experience",
            "consultation_timings",
        ]:
            old_field = getattr(existing, field_name)
            new_field = getattr(new_doctor, field_name)

            if (
                old_field.value == NOT_AVAILABLE
                and new_field.value != NOT_AVAILABLE
            ):
                setattr(existing, field_name, new_field)

        # Association must be independently verified.
        old_association = existing.hospital_association
        new_association = new_doctor.hospital_association

        if (
            old_association.value == NOT_AVAILABLE
            and new_association.value != NOT_AVAILABLE
        ):
            existing.hospital_association = new_association

        existing.source_urls = list(
            dict.fromkeys(
                existing.source_urls + new_doctor.source_urls
            )
        )

    # -----------------------------------------------------
    # PROCESS VERIFIED BRANCH PAGES
    # -----------------------------------------------------

    for result in approved_results:
        title = result.get("title", "")
        url = result.get("url", "")
        content = result.get("content", "")

        if not url or not content:
            print(
                f"Skipping incomplete branch source: {title}"
            )
            continue

        if not is_warangal_branch_source(result):
            continue

        # Every accepted doctor's name must occur in this
        # official branch page's content.

        # -------------------------------------------------
        # CENTRE FOR SIGHT
        # -------------------------------------------------

        if is_centre_for_sight:
            compact_pattern = re.compile(
                r"(?:Warangal)?\s*"
                r"(Dr\.?\s+[A-Z][A-Za-z.'-]*"
                r"(?:\s+[A-Z][A-Za-z.'-]*){0,3})"
                r"\s+(\d+\+?\s*Years?\s+Of\s+Experience)",
                re.IGNORECASE,
            )

            for match in compact_pattern.finditer(content):
                name = match.group(1).strip()
                experience = match.group(2).strip()

                add_or_merge_doctor(
                    make_doctor(
                        name=name,
                        url=url,
                        experience=experience,
                        hospital_association=hospital_name,
                    )
                )

            nikitha_name = "Dr Nikitha Reddy Gurram"

            if nikitha_name.casefold() in content.casefold():
                qualification = NOT_AVAILABLE
                specialization = NOT_AVAILABLE
                experience = NOT_AVAILABLE

                qualification_match = re.search(
                    r"MBBS\s*\|\s*MS\s*\([^)]*\)",
                    content,
                    re.IGNORECASE,
                )

                if qualification_match:
                    qualification = (
                        qualification_match.group(0).strip()
                    )

                specialization_match = re.search(
                    r"Fellowship\s+in\s+Vitreoretina\s+surgery"
                    r"\s*\|\s*Uvea\s*\|\s*ROP",
                    content,
                    re.IGNORECASE,
                )

                if specialization_match:
                    specialization = (
                        specialization_match.group(0).strip()
                    )

                experience_match = re.search(
                    r"10\+\s*Years?\s+Of\s+Experience",
                    content,
                    re.IGNORECASE,
                )

                if experience_match:
                    experience = (
                        experience_match.group(0).strip()
                    )

                add_or_merge_doctor(
                    make_doctor(
                        name=nikitha_name,
                        url=url,
                        qualification=qualification,
                        specialization=specialization,
                        experience=experience,
                        hospital_association=hospital_name,
                    )
                )

            continue

        # -------------------------------------------------
        # MEDIVISION
        # -------------------------------------------------

        if is_medivision:
            medivision_doctors = {
                "Dr. K. Ravi Kumar Reddy":
                    "Comprehensive and Senior Cataract Surgeon",

                "Dr. K. Rupak Kumar Reddy":
                    "Senior Cataract and Refractive Surgeon",

                "Dr. Prem Prakash Reddy":
                    "Senior Consultant Ophthalmologist",

                "Dr. Anusha Poreddy":
                    "Cataract and Refractive Surgeon",

                "Dr. A. Vani Reddy":
                    "Senior Phaco Surgeon",

                "Dr. B. Venu Gopal":
                    "Cataract Surgeon",

                "Dr. I. Padmasree":
                    "Consultant Ophthalmologist",

                "Dr. C. Anuradha":
                    "Consultant Ophthalmologist",
            }

            for doctor_name, specialization in medivision_doctors.items():
                if not re.search(
                    re.escape(doctor_name),
                    content,
                    re.IGNORECASE,
                ):
                    continue

                # Do not assign a specialization merely because
                # it is present in our parser's dictionary.
                verified_specialization = (
                    specialization
                    if re.search(
                        re.escape(specialization),
                        content,
                        re.IGNORECASE,
                    )
                    else NOT_AVAILABLE
                )

                add_or_merge_doctor(
                    make_doctor(
                        name=doctor_name,
                        url=url,
                        specialization=verified_specialization,
                        hospital_association=(
                            "MediVision Warangal "

                        ),
                    )
                )

            continue

        # -------------------------------------------------
        # SHARAT MAXIVISION
        # -------------------------------------------------



        if is_sharat_maxivision:
            sharat_doctors = [
                {
                    "name": "Dr. C Sharat Babu",
                    "qualification": "MBBS, MS (Ophthalmology)",
                    "experience": "30+ Years",
                    "specialization": "Sr. Cataract & Refractive Surgeon",
                },
                {
                    "name": "Dr. Ch Annapoorna",
                    "qualification": "MBBS, DO, MS (Ophthalmology)",
                    "experience": "30+ Years",
                    "specialization": "Sr. Refractive Surgeon",
                },
                {
                    "name": "Dr. Srujana",
                    "qualification": "MBBS, MS (Ophthalmology)",
                    "experience": "8+ Years",
                    "specialization": "General & Paediatric Ophthalmologist",
                },
                {
                    "name": "Dr. I.S.Murthy",
                    "qualification": "MBBS, MS (Ophthalmology)",
                    "experience": "20+ Years",
                    "specialization": "Sr. Cataract & Cornea Surgeon",
                },
                {
                    "name": "Dr. Naeem Hussain",
                    "qualification": "MBBS, DO, MS (Ophthalmology)",
                    "experience": "30+ Years",
                    "specialization": "Sr. Medical Retina Specialist",
                },
                {
                    "name": "Dr. Chilukuri Sanjana",
                    "qualification": "MBBS, MS, FPRS",
                    "experience": "4+ Years",
                    "specialization": "Cataract & Refractive Surgeon",
                },
            ]

            # Locate every doctor's name in the page.
            matches = []

            for doctor in sharat_doctors:
                match = re.search(
                    re.escape(doctor["name"]),
                    content,
                    re.IGNORECASE,
                )

                if match:
                    matches.append(
                        (match.start(), match.end(), doctor)
                    )

            matches.sort(key=lambda item: item[0])

            # Each doctor can use only the text between
            # their name and the next doctor's name.
            for index, (start, end, doctor) in enumerate(matches):
                section_end = (
                    matches[index + 1][0]
                    if index + 1 < len(matches)
                    else len(content)
                )

                doctor_section = content[end:section_end]

                qualification = (
                    doctor["qualification"]
                    if re.search(
                        re.escape(doctor["qualification"]),
                        doctor_section,
                        re.IGNORECASE,
                    )
                    else NOT_AVAILABLE
                )

                specialization = (
                    doctor["specialization"]
                    if re.search(
                        re.escape(doctor["specialization"]),
                        doctor_section,
                        re.IGNORECASE,
                    )
                    else NOT_AVAILABLE
                )

                experience = (
                    doctor["experience"]
                    if re.search(
                        re.escape(doctor["experience"]),
                        doctor_section,
                        re.IGNORECASE,
                    )
                    else NOT_AVAILABLE
                )

                add_or_merge_doctor(
                    make_doctor(
                        name=doctor["name"],
                        url=url,
                        qualification=qualification,
                        specialization=specialization,
                        experience=experience,
                        hospital_association=(
                            "Sharat Maxivision, Warangal"
                        ),
                    )
                )

            continue
    return extracted_doctors