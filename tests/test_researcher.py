
from agents import researcher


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
        if "qualifications experience" in query:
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
