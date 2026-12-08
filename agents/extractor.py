
"""
AI extraction module for WarangalEye Agent.
Uses Gemini to convert web search results into structured data.
"""

from google import genai
from google.genai import types
from tenacity import retry, stop_after_attempt, wait_exponential
from config.settings import GEMINI_API_KEY, GEMINI_MODEL
from schemas.hospital import Hospital
from schemas.doctor import Evidence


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
    stop=stop_after_attempt(2),
    wait=wait_exponential(multiplier=2, min=2, max=5)
)


@retry(
    stop=stop_after_attempt(2),
    wait=wait_exponential(multiplier=2, min=2, max=5),
    reraise=True
)
def generate_hospital_response(client, prompt):
    """Generate structured hospital data with retry handling."""

    return client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=Hospital,
            temperature=0.1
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
        print(f"Extraction failed for {title}: {error}")
        return None


def extract_hospitals(search_results):
    """Extract hospital records from multiple search results."""

    hospitals = []

    for result in search_results:
        hospital = extract_hospital_data(result)

        if hospital is not None:
            hospitals.append(hospital)

    return hospitals
