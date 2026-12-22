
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
from schemas.doctor import Doctor, Evidence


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
        in {429, 500, 502, 503, 504}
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

    title = search_result.get("title", "")
    url = search_result.get("url", "")
    content = (
        search_result.get("raw_content")
        or search_result.get("content", "")
    )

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
   timings, facilities or doctor details.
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
        client = get_gemini_client()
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
        lambda error: getattr(error, "code", None)
        in {429, 500, 502, 503, 504}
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
        # The branch page contains Warangal clinic information.
        # The official doctors directory is also accepted, but the
        # parser below requires each selected doctor's own card to
        # explicitly say "Based at: Warangal".
        return path in {
            "/eye-hospital-in-warangal",
            "/doctors",
        }

    if host in {
        "www.maxivisioneyehospital.com",
        "maxivisioneyehospital.com",
    }:
        return path == "/branches/warangal"

    if host in {"www.vasaneye.com", "vasaneye.com"}:
        return path == "/eye-hospital/warangal"

    return False


def is_warangal_doctor_profile(result, core_words):
    """Accept an official profile only when it explicitly says Warangal."""

    url = result.get("url", "").strip()
    content = result.get("raw_content") or result.get("content", "")
    if not url or not content:
        return False

    try:
        parsed = urlparse(url)
    except ValueError:
        return False

    host = (parsed.hostname or "").lower()
    path = parsed.path.lower().rstrip("/")
    return (
        host in {"centreforsight.net", "www.centreforsight.net"}
        and path.startswith("/doctor/")
        and bool(path.removeprefix("/doctor/"))
        and "warangal" in content.casefold()
        and core_words.casefold() in content.casefold()
    )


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
        - Vasan Eye Care

    Other hospitals return an empty doctor list until an official
    branch-specific roster parser is implemented.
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
    is_vasan = "vasan" in hospital_name_normalized

    # -----------------------------------------------------
    # VERIFY THE HOSPITAL'S OFFICIAL BRANCH SOURCE
    # -----------------------------------------------------

    approved_results = []
    profile_results = []

    for result in search_results:
        if is_centre_for_sight:
            profile_results.append(result) if is_warangal_doctor_profile(
                result, "dr."
            ) else None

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
        elif is_vasan:
            correct_hospital_source = host in {
                "vasaneye.com",
                "www.vasaneye.com",
            }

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
        specialization=NOT_AVAILABLE,
        experience=NOT_AVAILABLE,
        hospital_association=NOT_AVAILABLE,
        consultation_timings=NOT_AVAILABLE,
    ):
        return Doctor(
            name=make_evidence(name, url),
            specialization=make_evidence(specialization, url),
            experience=make_evidence(experience, url),
            consultation_timings=make_evidence(
                consultation_timings,
                url,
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
        content = result.get("raw_content") or result.get("content", "")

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
            roster_names = (
                "Dr. CH. Parameshwar Rao",
                "Dr. Praveen P",
                "Dr. Neeraja",
                "Dr Nikitha Reddy Gurram",
            )
            matches = []
            seen_names = set()
            for name in roster_names:
                match = re.search(re.escape(name), content, re.IGNORECASE)
                if match:
                    matches.append((match.start(), match.end(), name))
                    seen_names.add(normalize_name(name))

            compact_pattern = re.compile(
                r"(?:Warangal)?\s*"
                r"(Dr\.?\s+[A-Z][A-Za-z.'-]*"
                r"(?:\s+[A-Z][A-Za-z.'-]*){0,3})"
                r"\s+(\d+\+?\s*Years?\s+Of\s+Experience)",
                re.IGNORECASE,
            )
            for match in compact_pattern.finditer(content):
                name = match.group(1).strip()
                if normalize_name(name) not in seen_names:
                    matches.append((match.start(1), match.end(1), name))
                    seen_names.add(normalize_name(name))

            matches.sort(key=lambda item: item[0])
            for index, (start, end, name) in enumerate(matches):
                section_end = (
                    matches[index + 1][0]
                    if index + 1 < len(matches)
                    else len(content)
                )
                doctor_section = content[start:section_end]
                specialization = extract_specialization(
                    doctor_section.splitlines()
                )
                experience_match = re.search(
                    r"\b\d+\+?\s*Years?"
                    r"(?:\s+Of\s+Experience|\s+Experience|\s+Exp)?\b",
                    doctor_section,
                    re.IGNORECASE,
                )
                experience = (
                    experience_match.group(0)
                    if experience_match
                    else NOT_AVAILABLE
                )

                add_or_merge_doctor(
                    make_doctor(
                        name=name,
                        url=url,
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
            parsed_path = urlparse(url).path.lower().rstrip("/")

            # The official /doctors/ directory explicitly identifies
            # doctors whose base is Warangal. Do not treat every doctor
            # on this directory as a Warangal doctor.
            if parsed_path == "/doctors":
                medivision_warangal_doctors = {
                    "Dr. B. V. Mallikarjun": {
                        "specialization": "Cataract & Comprehensive Consultant",
                    },
                    "Dr. M. Mahesh": {
                        "specialization": "Cataract Consultant",
                    },
                    "Dr. D. Vaidehi": {
                        "specialization": "Consultant Ophthalmologist",
                    },
                }

                # Locate known doctor names first. The next doctor heading
                # bounds the current card so details are not borrowed from
                # a different doctor's entry.
                doctor_matches = []
                for doctor_name, details in medivision_warangal_doctors.items():
                    match = re.search(
                        re.escape(doctor_name),
                        content,
                        re.IGNORECASE,
                    )
                    if match:
                        doctor_matches.append(
                            (match.start(), match.end(), doctor_name, details)
                        )

                doctor_matches.sort(key=lambda item: item[0])

                for name_start, name_end, doctor_name, details in doctor_matches:
                    # Stop at the next doctor heading in the directory,
                    # including doctors outside our three-person shortlist.
                    next_heading = re.search(
                        r"\bDr\.?\s+[A-Z]",
                        content[name_end:],
                        re.IGNORECASE,
                    )
                    section_end = (
                        name_end + next_heading.start()
                        if next_heading
                        else min(len(content), name_end + 700)
                    )
                    doctor_section = content[name_start:section_end]

                    based_at_warangal = re.search(
                        r"Based\s+at\s*:\s*Warangal\b",
                        doctor_section,
                        re.IGNORECASE,
                    )

                    if not based_at_warangal:
                        print(
                            f"Skipping {doctor_name}: directory does not "
                            "explicitly identify Warangal as the base."
                        )
                        continue

                    specialization = (
                        details["specialization"]
                        if re.search(
                            re.escape(details["specialization"]),
                            doctor_section,
                            re.IGNORECASE,
                        )
                        else NOT_AVAILABLE
                    )

                    add_or_merge_doctor(
                        make_doctor(
                            name=doctor_name,
                            url=url,
                            specialization=specialization,
                            hospital_association="MediVision Warangal",
                        )
                    )

                continue

            # The Warangal branch page lists specialists patients may
            # see, but does not establish that every listed consultant is
            # permanently based there. Use the explicit /doctors/ base
            # labels above for the strict branch roster.
            if parsed_path == "/eye-hospital-in-warangal":
                continue

            continue

        # -------------------------------------------------
        # SHARAT MAXIVISION
        # -------------------------------------------------



        if is_sharat_maxivision:
            sharat_doctors = [
                {
                    "name": "Dr. C Sharat Babu",
                    "experience": "30+ Years",
                    "specialization": "Sr. Cataract & Refractive Surgeon",
                },
                {
                    "name": "Dr. Ch Annapoorna",
                    "experience": "30+ Years",
                    "specialization": "Sr. Refractive Surgeon",
                },
                {
                    "name": "Dr. Srujana",
                    "experience": "8+ Years",
                    "specialization": "General & Paediatric Ophthalmologist",
                },
                {
                    "name": "Dr. I.S.Murthy",
                    "experience": "20+ Years",
                    "specialization": "Sr. Cataract & Cornea Surgeon",
                },
                {
                    "name": "Dr. Naeem Hussain",
                    "experience": "30+ Years",
                    "specialization": "Sr. Medical Retina Specialist",
                },
                {
                    "name": "Dr. Chilukuri Sanjana",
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
                        specialization=specialization,
                        experience=experience,
                        hospital_association=(
                            "Sharat Maxivision, Warangal"
                        ),
                    )
                )

            continue

        # -------------------------------------------------
        # VASAN EYE CARE
        # -------------------------------------------------

        if is_vasan:
            vasan_doctor_names = [
                "Dr. Rudhira Reddy",
                "Dr. Sardar MD Khan",
                "Dr. Udit Ajmani",
                "Dr. Kaluvala Raj Kumar",
                "Dr. P Venkatram Narsaiah",
                "Dr. Manoj Kumar Phulari",
            ]
            matches = []
            for doctor_name in vasan_doctor_names:
                match = re.search(
                    re.escape(doctor_name),
                    content,
                    re.IGNORECASE,
                )
                if match:
                    matches.append((match.start(), match.end(), doctor_name))
            matches.sort(key=lambda item: item[0])

            for index, (start, end, doctor_name) in enumerate(matches):
                section_end = (
                    matches[index + 1][0]
                    if index + 1 < len(matches)
                    else len(content)
                )
                doctor_section = content[start:section_end]
                specialization = extract_specialization(
                    doctor_section.splitlines()
                )
                experience_match = re.search(
                    r"\b\d+\+?\s*(?:years?|yrs?)"
                    r"(?:\s+of\s+experience)?\b",
                    doctor_section,
                    re.IGNORECASE,
                )
                experience = (
                    experience_match.group(0)
                    if experience_match
                    else NOT_AVAILABLE
                )
                add_or_merge_doctor(
                    make_doctor(
                        name=doctor_name,
                        url=url,
                        specialization=specialization,
                        experience=experience,
                        hospital_association="Vasan Eye Care Warangal",
                    )
                )

            continue

    for result in profile_results:
        url = result.get("url", "")
        content = result.get("raw_content") or result.get("content", "")
        if not url or not content:
            continue

        for doctor in extracted_doctors:
            if doctor.name.value.casefold() not in content.casefold():
                continue
            profile_record = make_doctor(
                name=doctor.name.value,
                url=url,
                specialization=extract_specialization(
                    content.splitlines()
                ),
                experience=(
                    experience_match.group(0)
                    if (experience_match := re.search(
                        r"\b\d+\+?\s*(?:years?|yrs?)"
                        r"(?:\s+of\s+experience)?\b",
                        content,
                        re.IGNORECASE,
                    ))
                    else NOT_AVAILABLE
                ),
            )
            add_or_merge_doctor(profile_record)

    return extracted_doctors


def enrich_doctor_details(doctors, search_results):
    """Fill unavailable doctor fields from matching same-hospital sources."""

    def evidence(value, source_url):
        return Evidence(
            value=value,
            source_url=source_url,
            confidence="high",
        )

    for result in search_results:
        url = result.get("url", "")
        content = result.get("raw_content") or result.get("content", "")
        if not url or not content:
            continue

        try:
            source_host = (urlparse(url).hostname or "").lower()
        except ValueError:
            continue
        if source_host.startswith("www."):
            source_host = source_host[4:]

        for doctor in doctors:
            name = doctor.name.value.strip()
            try:
                association_host = (
                    urlparse(
                        doctor.hospital_association.source_url
                    ).hostname
                    if doctor.hospital_association.source_url
                    else None
                )
            except ValueError:
                continue
            if association_host and association_host.lower().startswith(
                "www."
            ):
                association_host = association_host[4:]
            name_start = content.casefold().find(name.casefold())
            if (
                not name
                or name == NOT_AVAILABLE
                or name_start < 0
                or source_host != (association_host or "").lower()
            ):
                continue

            name_end = name_start + len(name)
            next_doctor = re.search(
                r"\bDr\.?\s+[A-Z]",
                content[name_end:],
                re.IGNORECASE,
            )
            section_end = (
                name_end + next_doctor.start()
                if next_doctor
                else len(content)
            )
            doctor_section = content[name_start:section_end]
            specialization = extract_specialization(
                doctor_section.splitlines()
            )
            experience_match = re.search(
                r"\b\d+\+?\s*(?:years?|yrs?)"
                r"(?:\s+of\s+experience)?\b",
                doctor_section,
                re.IGNORECASE,
            )
            timings = next(
                (
                    line.strip()
                    for line in doctor_section.splitlines()
                    if re.search(
                        r"\b(?:consultation|consulting|doctor's timings|"
                        r"consultation hours)\b",
                        line,
                        re.IGNORECASE,
                    )
                    and re.search(
                        r"\b(?:am|pm|monday|tuesday|wednesday|thursday|"
                        r"friday|saturday|sunday)\b",
                        line,
                        re.IGNORECASE,
                    )
                ),
                NOT_AVAILABLE,
            )

            for field_name, value in (
                ("specialization", specialization),
                (
                    "experience",
                    experience_match.group(0)
                    if experience_match
                    else NOT_AVAILABLE,
                ),
                ("consultation_timings", timings),
            ):
                field = getattr(doctor, field_name)
                if (
                    field.value.strip().casefold()
                    in {"", NOT_AVAILABLE.casefold()}
                    and value != NOT_AVAILABLE
                ):
                    setattr(doctor, field_name, evidence(value, url))

            doctor.source_urls = list(dict.fromkeys(
                doctor.source_urls + [url]
            ))

    return doctors