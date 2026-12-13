
"""
Researcher agent for WarangalEye Agent.
Finds eye hospitals and doctors in Warangal.
"""

from tools.web_search import (
    search_eye_hospitals as search_eye_hospitals_from_web,
    search_web
)


def research_eye_hospitals():
    """Research eye hospitals and preserve search status."""

    print("\nStarting hospital research...")

    search_report = search_eye_hospitals_from_web()

    results = search_report["results"]

    print(f"Research completed. Found {len(results)} unique results.")
    print(f"Successful searches: {search_report['successful_searches']}")
    print(f"Failed searches: {search_report['failed_searches']}")

    return search_report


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
        if result.get("url"):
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


def research_doctors_for_hospital(hospital_name, return_report=False):
    """Find doctors explicitly associated with a specific eye hospital."""

    print(f"\nSearching doctors at: {hospital_name}")

    is_centre_for_sight = "centre for sight" in hospital_name.strip().lower()
    is_sharat_maxivision = "sharat maxivision" in hospital_name.strip().lower()
    is_medivision = "medivision" in hospital_name.strip().lower()

    queries = [
    (
        f'"{hospital_name}" Warangal Telangana '
        f'ophthalmologist doctors consultants'
    ),
    (
        f'site:centreforsight.net/eye-hospitals-in-india/warangal '
        f'ophthalmologists doctors'
        if is_centre_for_sight
        else (
            f'site:maxivisioneyehospital.com/branches/warangal '
            f'doctors ophthalmologists'
            if is_sharat_maxivision
            else (
                f'site:medivisioneyecare.com/eye-hospital-in-warangal '
                f'doctors ophthalmologists'
                if is_medivision
                else f'"{hospital_name}" Warangal doctor profile ophthalmologist'
            )
        )
    ),
    (
        f'site:centreforsight.net/doctor/ Warangal ophthalmologist'
        if is_centre_for_sight
        else (
            f'"{hospital_name}" Warangal doctors '
            f'qualifications experience specialization'
        )
    ),
]

    all_results = []
    seen_urls = set()
    successful_searches = 0
    failed_searches = 0

    for query in queries:
        print(f"\nSearching: {query}")

        try:
            results = search_web(
                query,
                max_results=5,
                raise_errors=True
            )

            successful_searches += 1

            for result in results:
                url = result.get("url", "").strip()

                if url and url not in seen_urls:
                    seen_urls.add(url)
                    all_results.append(result)

        except Exception as error:
            failed_searches += 1
            print(f"Doctor search failed: {error}")

    print(
        f"\nFound {len(all_results)} unique doctor sources "
        f"for {hospital_name}."
    )
    print(f"Successful doctor searches: {successful_searches}")
    print(f"Failed doctor searches: {failed_searches}")

    if return_report:
        return {
            "results": all_results,
            "successful_searches": successful_searches,
            "failed_searches": failed_searches
        }

    return all_results
