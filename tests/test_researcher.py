
from agents import researcher
from tools.web_search import normalize_and_deduplicate_results
from schemas.doctor import Doctor, Evidence
from schemas.hospital import Hospital


def test_doctor_search_returns_list_by_default(monkeypatch):
    monkeypatch.setattr(
        researcher,
        "search_web",
        lambda query, max_results=5, raise_errors=False: [
            {"title": "Doctor profile", "url": "https://example.com/doctor"}
        ]
    )

    result = researcher.research_doctors_for_hospital(
        "Test Eye Hospital"
    )

    assert isinstance(result, list)
    assert len(result) == 1


def test_doctor_search_returns_report_when_requested(monkeypatch):
    def fake_search(query, max_results=5, raise_errors=False):
        if "experience specialization" in query:
            raise RuntimeError("Simulated search failure")

        return [
            {"title": "Doctor profile", "url": "https://example.com/doctor"}
        ]

    monkeypatch.setattr(researcher, "search_web", fake_search)

    report = researcher.research_doctors_for_hospital(
        "Test Eye Hospital",
        return_report=True
    )

    assert len(report["results"]) == 1
    assert report["successful_searches"] == 2
    assert report["failed_searches"] == 1


def test_centre_for_sight_name_matches_warangal_branch(monkeypatch):
    captured_queries = []

    def fake_search(query, max_results=5, raise_errors=False):
        captured_queries.append(query)
        return []

    monkeypatch.setattr(researcher, "search_web", fake_search)

    researcher.research_doctors_for_hospital(
        "Centre For Sight, Warangal",
        return_report=True
    )

    assert any(
        "site:centreforsight.net/doctor/" in query
        for query in captured_queries
    )


def test_sharat_maxivision_uses_official_warangal_branch_query(monkeypatch):
    captured_queries = []

    def fake_search(query, max_results=5, raise_errors=False):
        captured_queries.append(query)
        return []

    monkeypatch.setattr(researcher, "search_web", fake_search)

    researcher.research_doctors_for_hospital(
        "Sharat Maxivision Super Speciality Eye Hospitals",
        return_report=True
    )

    assert any(
        "site:maxivisioneyehospital.com/branches/warangal" in query
        for query in captured_queries
    )


def test_medivision_uses_official_warangal_branch_query(monkeypatch):
    captured_queries = []

    def fake_search(query, max_results=5, raise_errors=False):
        captured_queries.append(query)
        return []

    monkeypatch.setattr(researcher, "search_web", fake_search)

    researcher.research_doctors_for_hospital(
        "MediVision Warangal",
        return_report=True
    )

    assert any(
        "site:medivisioneyecare.com/eye-hospital-in-warangal" in query
        for query in captured_queries
    )


def test_doctor_results_are_normalized_and_deduplicated():
    results = normalize_and_deduplicate_results([
        {
            "title": "A",
            "url": "https://www.example.com/doctor/?utm_source=test",
        },
        {
            "title": "A duplicate",
            "url": "https://example.com/doctor",
        },
        {
            "title": "Invalid",
            "url": "javascript:alert(1)",
        },
    ])

    assert len(results) == 1
    assert results[0]["url"] == "https://example.com/doctor"


def test_missing_hospital_search_uses_only_genuinely_missing_fields(
    monkeypatch,
):
    hospital = Hospital(
        hospital_name=Evidence(
            value="Example Eye Hospital",
            source_url="https://example.com",
        ),
        address=Evidence(
            value="1 Main Road",
            source_url="https://example.com",
        ),
    )
    known = Hospital(
        hospital_name=hospital.hospital_name,
        website=Evidence(
            value="https://example.com",
            source_url="https://example.com",
        ),
    )
    queries = []
    monkeypatch.setattr(
        researcher,
        "search_web",
        lambda query, **kwargs: (
            queries.append(query)
            or [{"url": "https://example.com/contact"}]
        ),
    )

    report = researcher.research_missing_hospital_fields(hospital, known)

    assert len(queries) == 1
    assert "contact phone number" in queries[0]
    assert "full street address" not in queries[0]
    assert "official website" not in queries[0]
    assert report["successful_searches"] == 1


def test_doctor_detail_search_is_specific_and_skips_populated_fields(
    monkeypatch,
):
    doctor = Doctor(
        name=Evidence(
            value="Dr Example",
            source_url="https://example.com/doctor",
        ),
        specialization=Evidence(
            value="Retina specialist",
            source_url="https://example.com/doctor",
        ),
    )
    known = Doctor(
        name=doctor.name,
        experience=Evidence(
            value="12 years",
            source_url="https://example.com/doctor",
        ),
    )
    queries = []
    monkeypatch.setattr(
        researcher,
        "search_web",
        lambda query, **kwargs: (
            queries.append(query)
            or [{"url": "https://example.com/profile"}]
        ),
    )

    report = researcher.research_missing_doctor_fields(
        "Example Eye Hospital",
        [doctor],
        [known],
    )

    assert len(queries) == 1
    assert '"Dr Example"' in queries[0]
    assert "consultation timings" in queries[0]
    assert "specialization" not in queries[0]
    assert "years of experience" not in queries[0]
    assert report["successful_searches"] == 1
