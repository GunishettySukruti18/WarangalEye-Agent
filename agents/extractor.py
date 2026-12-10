
"""
AI extraction module for WarangalEye Agent.
Uses Gemini to convert web search results into structured data.
"""

from google import genai
from google.genai import types
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential
)
from config.settings import GEMINI_API_KEY, GEMINI_MODEL
from schemas.hospital import Hospital
from schemas.doctor import Evidence
from pydantic import BaseModel, Field
from schemas.doctor import Doctor
import json
import re

class DoctorExtraction(BaseModel):
    """Structured response containing doctors at a hospital."""

    doctors: list[Doctor] = Field(default_factory=list)



def get_gemini_client():
    """Create a Gemini API client with a request timeout."""

    if not GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY is missing from .env")

    return genai.Client(
        api_key=GEMINI_API_KEY,
        http_options=types.HttpOptions(
            timeout=15000
        )
    )


def validate_sources(hospital, allowed_urls):
    """
    Ensure every extracted factual value uses a URL
    from the supplied search results.
    """

    # Check hospital information
    for field_name in [
        "hospital_name",
        "address",
        "contact_number",
        "working_hours",
        "website",
        "google_maps_link",
        "rating"
    ]:
        evidence = getattr(hospital, field_name)

        if (
            evidence.value != "Not available"
            and evidence.source_url not in allowed_urls
        ):
            raise ValueError(
                f"Unverified source for hospital field: {field_name}"
            )

    # Check facilities
    for facility in hospital.facilities:
        if (
            facility.value != "Not available"
            and facility.source_url not in allowed_urls
        ):
            raise ValueError("Unverified source for a facility.")

    # Check doctor information
    for doctor in hospital.doctors:
        for field_name in [
            "name",
            "qualification",
            "specialization",
            "experience",
            "consultation_timings"
        ]:
            evidence = getattr(doctor, field_name)

            if (
                evidence.value != "Not available"
                and evidence.source_url not in allowed_urls
            ):
                raise ValueError(
                    f"Unverified source for doctor field: {field_name}"
                )

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=2, min=2, max=10),
    retry=retry_if_exception(
        lambda error: getattr(error, "code", None)
        in {500, 502, 503, 504}
    ),
    reraise=True
)

def generate_hospital_response(client, prompt):
    """Generate structured hospital data with selective retry handling."""

    return client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=Hospital,
            temperature=0.1,
            http_options=types.HttpOptions(timeout=60000)
        )
    )



def extract_hospital_data(search_result):
    """
    Extract one hospital's information from one web search result.
    """

    client = get_gemini_client()

    title = search_result.get("title", "")
    url = search_result.get("url", "")
    content = search_result.get("content", "")

    if not url or not content:
        print("Skipping result because URL or content is missing.")
        return None

    prompt = f"""
You are a careful medical directory research assistant.

Extract information about ONE eye hospital from the
following web search result.

SEARCH RESULT TITLE:
{title}

SOURCE URL:
{url}

WEBSITE CONTENT:
{content}

INSTRUCTIONS:

1. Extract only information explicitly supported by this content.
2. Do not invent hospital names, doctor names, qualifications,
   experience, contact numbers, timings, ratings or facilities.
3. Use "Not available" for missing information.
4. Every available factual field must have the exact SOURCE URL
   given above as its source_url.
5. Use confidence "high", "medium" or "low".
6. If the page is a general directory or list of multiple hospitals,
   do not combine different hospitals into one record.
7. Extract doctor details only when explicitly mentioned.
8. Do not treat a hospital's general services as a doctor's
   personal specialization.
9. Return structured data matching the Hospital schema.
"""

    try:
        response = generate_hospital_response(client, prompt)

        hospital = response.parsed

        if hospital is None:
            raise ValueError("Gemini did not return structured data.")

        if isinstance(hospital, dict):
            hospital = Hospital.model_validate(hospital)

        validate_sources(hospital, {url})

        if hospital.hospital_name.value == "Not available":
            print(f"No clear hospital identified in: {title}")
            return None

        hospital.source_urls = [url]

        print(
            "Successfully extracted:",
            hospital.hospital_name.value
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


def extract_hospitals(search_results):
    hospitals = []
    seen_hospitals = set()
    seen_urls = set()

    for result in search_results:
        title = result.get("title", "").lower()
        url = result.get("url", "").lower().rstrip("/")

        # Skip irrelevant sources
        if (
            "youtube.com" in url
            or "lybrate.com" in url
            or "starhealth.in" in url
            or "/doctors/location/" in url
            or "ophthalmologists" in title
            or "eye surgeons" in title
        ):
            print(f"Skipping irrelevant result: {result.get('title')}")
            continue

        # Keep hospital-specific pages only
        if not any(word in title for word in [
            "eye hospital",
            "eye care",
            "maxivision",
            "medivision",
        ]):
            print(f"Skipping non-hospital result: {result.get('title')}")
            continue

        # Avoid processing the same URL twice
        if url in seen_urls:
            print(f"Skipping duplicate URL: {url}")
            continue

        seen_urls.add(url)

        hospital = extract_hospital_data(result)

        if hospital is None:
            continue

        hospital_name = hospital.hospital_name.value.strip().lower()

        # Avoid duplicate hospitals with the same extracted name
        if hospital_name != "not available":
            if hospital_name in seen_hospitals:
                print(f"Skipping duplicate hospital: {hospital_name}")
                continue

            seen_hospitals.add(hospital_name)

        hospitals.append(hospital)

    print(f"\nUnique hospitals extracted: {len(hospitals)}")

    return hospitals

@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=2, min=2, max=5),
    retry=retry_if_exception(lambda error: getattr(error, "code", None) == 503),
    reraise=True
)
def generate_doctor_response(client, prompt):
    """Generate doctor data, retrying temporary Gemini availability errors."""

    return client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.1,
            http_options=types.HttpOptions(timeout=60000)
        )
    )




def extract_doctors_for_hospital(hospital_name, search_results):
    """Extract each doctor's details from their own source section."""

    extracted_doctors = []
    seen_names = set()

    for result in search_results:
        title = result.get("title", "")
        url = result.get("url", "")
        content = result.get("content", "")

        if not url or not content:
            continue

        # Check whether the source is associated with this hospital.
        hospital_words = re.findall(r"[a-z]+", hospital_name.lower())

        ignored_words = {
            "warangal", "telangana", "india",
            "hospital", "hospitals", "eye", "clinic",
            "clinics", "the", "at", "super", "speciality"
        }

        core_words = [
            word for word in hospital_words
            if word not in ignored_words
        ]

        source_text = (title + " " + url + " " + content).lower()

        if not core_words or not all(
            word in source_text for word in core_words
        ):
            print(f"Skipping unrelated source: {title}")
            continue

        # Find doctor names.
        doctor_pattern = (
            r"\bDr\.?\s+[A-Z][A-Za-z.'-]*"
            r"(?:[ \t]+[A-Z][A-Za-z.'-]*){0,2}"
        )

        matches = list(re.finditer(doctor_pattern, content))

        for index, match in enumerate(matches):
            doctor_name = match.group(0).strip()

            name_key = re.sub(
                r"\s+", " ", doctor_name.casefold()
            )

            if name_key in seen_names:
                continue

            # Get only this doctor's section.
            start = match.end()
            end = (
                matches[index + 1].start()
                if index + 1 < len(matches)
                else len(content)
            )

            context = content[start:end]

            lines = [
                line.strip()
                for line in context.splitlines()
                if line.strip()
            ]

            # Extract experience.
            experience = "Not available"

            experience_match = re.search(
                r"\b\d+\+?\s*Years?\s*(?:Exp(?:erience)?)?",
                context,
                re.IGNORECASE
            )

            if experience_match:
                experience = experience_match.group(0).strip()

            qualification = "Not available"
            specialization = "Not available"

            credential_pattern = (
                r"\b(?:MBBS|MS|MD|DO|DNB|FPRS|FRCS|"
                r"DOMS|FICO|FACS|FLVPEI)\b"
                r"(?:\s*\([^)]*\))?"
            )

            # First, check lines after the doctor's name.
            for line in lines:
                credential_matches = list(
                    re.finditer(
                        credential_pattern,
                        line,
                        re.IGNORECASE
                    )
                )

                if credential_matches:
                    first = credential_matches[0]
                    last = credential_matches[-1]

                    qualification = line[
                        first.start():last.end()
                    ].strip(" ,;|")

                    break

            # If not found, check the lines before the doctor's name.
            if qualification == "Not available":
                previous_lines = [
                    line.strip()
                    for line in content[:match.start()].splitlines()
                    if line.strip()
                ]

                for previous_line in reversed(previous_lines[-4:]):
                    if re.search(
                        credential_pattern,
                        previous_line,
                        re.IGNORECASE
                    ):
                        qualification = previous_line.strip(" ,;|")
                        break

            # Extract specialization from this doctor's section.
            for line_index, candidate in enumerate(lines):
                candidate = candidate.strip()

                if candidate.lower() in {
                    "specialisations",
                    "specializations"
                }:
                    continue

                # Remove experience text attached to specialization.
                candidate = re.sub(
                    r"\s*\d+\+?\s*Years?\s+Of\s+Experience.*$",
                    "",
                    candidate,
                    flags=re.IGNORECASE
                ).strip()

                if not candidate:
                    continue

                if re.search(
                    r"\b(Warangal|Telangana|India)\b|"
                    r"Request Appointment",
                    candidate,
                    re.IGNORECASE
                ):
                    continue

                if re.search(
                    credential_pattern,
                    candidate,
                    re.IGNORECASE
                ):
                    continue

                specialization = candidate.strip(" ,;:-")
                break

            doctor = Doctor(
                name={
                    "value": doctor_name,
                    "source_url": url,
                    "confidence": "medium"
                },
                qualification={
                    "value": qualification,
                    "source_url": (
                        url if qualification != "Not available"
                        else None
                    ),
                    "confidence": "medium"
                },
                specialization={
                    "value": specialization,
                    "source_url": (
                        url if specialization != "Not available"
                        else None
                    ),
                    "confidence": "medium"
                },
                experience={
                    "value": experience,
                    "source_url": (
                        url if experience != "Not available"
                        else None
                    ),
                    "confidence": "medium"
                },
                consultation_timings={
                    "value": "Not available",
                    "source_url": None,
                    "confidence": "low"
                },
                source_urls=[url]
            )

            extracted_doctors.append(doctor)
            seen_names.add(name_key)

    print(
        f"Extracted {len(extracted_doctors)} doctors "
        f"for {hospital_name}."
    )

    return extracted_doctors
