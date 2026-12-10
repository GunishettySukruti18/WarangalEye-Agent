
"""
Researcher agent for WarangalEye Agent.
Finds eye hospitals and doctors in Warangal.
"""

from tools.web_search import search_eye_hospitals, search_web


def research_eye_hospitals():
    """Research eye hospitals in Warangal."""

    print("\nStarting hospital research...")

    results = search_eye_hospitals()

    print(f"Research completed. Found {len(results)} unique results.")

    return results


def research_doctors():
    """Research ophthalmologists in Warangal."""

    print("\nStarting doctor research...")

    queries = [
        "Ophthalmologists in Warangal Telangana India",
        "Eye specialists and eye surgeons in Warangal",
        "Eye doctors consultation timings Warangal"
    ]

    all_results = []

    for query in queries:
        print(f"\nSearching: {query}")

        results = search_web(query, max_results=5)
        all_results.extend(results)

    # Remove duplicate URLs
    unique_results = {}

    for result in all_results:
        if result["url"]:
            unique_results[result["url"]] = result

    results = list(unique_results.values())

    print(f"Doctor research completed. Found {len(results)} unique results.")

    return results


def research_all():
    """Research both hospitals and doctors."""

    hospitals = research_eye_hospitals()
    doctors = research_doctors()

    return {
        "hospital_results": hospitals,
        "doctor_results": doctors
    }


def research_doctors_for_hospital(hospital_name):
    """Find doctors specifically associated with a hospital."""

    print(f"\nSearching doctors at: {hospital_name}")

    query = (
        f"Ophthalmologists doctors working at {hospital_name} "
        f"Warangal Telangana qualifications consultation timings"
    )

    results = search_web(query, max_results=3)

    print(
        f"Found {len(results)} doctor-related sources "
        f"for {hospital_name}."
    )

    return results
