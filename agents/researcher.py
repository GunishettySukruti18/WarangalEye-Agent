
"""
Researcher agent for WarangalEye Agent.
Finds eye hospitals and doctors in Warangal.
"""

from tools.web_search import (
    search_eye_hospitals as search_eye_hospitals_from_web,
    search_web,
    normalize_and_deduplicate_results,
)


def _field_value(record, field_name):
    evidence = getattr(record, field_name, None)
    if field_name == "facilities":
        return (
            "Available"
            if any(
                getattr(item, "value", "").strip()
                and getattr(item, "value", "").strip().casefold()
                != "not available"
                for item in evidence or []
            )
            else "Not available"
        )
    value = getattr(evidence, "value", None)
    if not isinstance(value, str) or not value.strip():
        return "Not available"
    return value.strip()


def research_missing_hospital_fields(hospital, known_hospital=None):
    """Search only for hospital fields unavailable in both records."""

    fields = {
        "address": "full street address",
        "contact_number": "official contact phone number",
        "website": "official website",
        "working_hours": "branch working hours including Sunday OPD hours",
        "facilities": "eye treatments and facilities",
    }
    missing = [
        description
        for field_name, description in fields.items()
        if _field_value(hospital, field_name) == "Not available"
        and (
            known_hospital is None
            or _field_value(known_hospital, field_name) == "Not available"
        )
    ]
    if not missing:
        return {"results": [], "successful_searches": 0, "failed_searches": 0}

    query = (
        f'"{hospital.hospital_name.value}" Warangal Telangana '
        f'official hospital {" ".join(missing)}'
    )
    try:
        results = search_web(query, max_results=5, raise_errors=True)
    except Exception as error:
        print(f"Hospital detail search failed: {error}")
        return {"results": [], "successful_searches": 0, "failed_searches": 1}

    return {
        "results": normalize_and_deduplicate_results(results),
        "successful_searches": 1,
        "failed_searches": 0,
    }


def research_missing_doctor_fields(
    hospital_name,
    doctors,
    known_doctors=None,
):
    """Search individually for fields still missing from branch doctors."""

    known_by_name = {
        _field_value(doctor, "name").casefold(): doctor
        for doctor in (known_doctors or [])
    }
    results = []
    successful_searches = 0
    failed_searches = 0
    hospital_key = hospital_name.casefold()
    preferred_domain = next(
        (
            domain
            for name, domain in (
                ("centre for sight", "centreforsight.net"),
                ("sharat maxivision", "maxivisioneyehospital.com"),
                ("medivision", "medivisioneyecare.com"),
                ("vasan", "vasaneye.com"),
            )
            if name in hospital_key
        ),
        None,
    )

    search_targets = list(doctors)
    current_names = {
        _field_value(doctor, "name").casefold()
        for doctor in doctors
    }
    search_targets.extend(
        doctor
        for doctor in (known_doctors or [])
        if _field_value(doctor, "name").casefold() not in current_names
    )

    for doctor in search_targets:
        name = _field_value(doctor, "name")
        known = known_by_name.get(name.casefold())
        missing_fields = []
        for field_name, label in (
            ("specialization", "specialization"),
            ("experience", "years of experience"),
            ("consultation_timings", "consultation timings"),
        ):
            if _field_value(doctor, field_name) != "Not available":
                continue
            if known is not None and _field_value(known, field_name) != "Not available":
                continue
            missing_fields.append(label)

        if name == "Not available" or not missing_fields:
            continue

        query = (
            f'"{name}" "{hospital_name}" Warangal '
            f'{" ".join(missing_fields)} official profile'
        )
        try:
            results.extend(search_web(
                query,
                max_results=3,
                raise_errors=True,
                preferred_domains=(
                    [preferred_domain] if preferred_domain else None
                ),
            ))
            successful_searches += 1
        except Exception as error:
            failed_searches += 1
            print(f"Doctor detail search failed for {name}: {error}")

    return {
        "results": normalize_and_deduplicate_results(results),
        "successful_searches": successful_searches,
        "failed_searches": failed_searches,
    }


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

    results = normalize_and_deduplicate_results(all_results)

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
    is_vasan = "vasan" in hospital_name.strip().lower()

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
                else (
                    f'site:vasaneye.com/eye-hospital/warangal '
                    f'doctors ophthalmologists'
                    if is_vasan
                    else f'"{hospital_name}" Warangal doctor profile ophthalmologist'
                )
            )
        )
    ),
    (
        f'site:centreforsight.net/doctor/ Warangal ophthalmologist'
        if is_centre_for_sight
        else (
            f'"{hospital_name}" Warangal doctors '
            f'experience specialization'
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

                normalized = normalize_and_deduplicate_results([result])
                for normalized_result in normalized:
                    url = normalized_result["url"]
                    if url not in seen_urls:
                        seen_urls.add(url)
                        all_results.append(normalized_result)

        except Exception as error:
            failed_searches += 1
            print(f"Doctor search failed: {error}")

    print(
        f"\nFound {len(all_results)} unique doctor sources "
        f"for {hospital_name}."
    )
    print(f"Successful doctor searches: {successful_searches}")
    print(f"Failed doctor searches: {failed_searches}")

    all_results = normalize_and_deduplicate_results(all_results)

    if return_report:
        return {
            "results": all_results,
            "successful_searches": successful_searches,
            "failed_searches": failed_searches
        }

    return all_results
