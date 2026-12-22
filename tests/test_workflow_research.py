
from workflow import workflow as wf
from types import SimpleNamespace
from schemas.doctor import Doctor, Evidence
from schemas.hospital import Hospital


def disable_follow_up_research(monkeypatch):
    empty_report = {
        "results": [],
        "successful_searches": 0,
        "failed_searches": 0,
    }
    monkeypatch.setattr(wf, "get_all_hospitals", lambda: [])
    monkeypatch.setattr(
        wf,
        "research_missing_hospital_fields",
        lambda *args: empty_report,
    )
    monkeypatch.setattr(
        wf,
        "research_missing_doctor_fields",
        lambda *args: empty_report,
    )


def test_research_node_success(monkeypatch):
    monkeypatch.setattr(
        wf,
        "research_eye_hospitals",
        lambda: {
            "results": [{"url": "https://example.com"}],
            "successful_searches": 4,
            "failed_searches": 0,
        },
    )

    result = wf.research_node({})

    assert result["research_status"] == "successful"
    assert len(result["search_results"]) == 1


def test_research_node_partial(monkeypatch):
    monkeypatch.setattr(
        wf,
        "research_eye_hospitals",
        lambda: {
            "results": [{"url": "https://example.com"}],
            "successful_searches": 3,
            "failed_searches": 1,
        },
    )

    result = wf.research_node({})

    assert result["research_status"] == "partial"


def test_research_node_failure(monkeypatch):
    monkeypatch.setattr(
        wf,
        "research_eye_hospitals",
        lambda: {
            "results": [],
            "successful_searches": 0,
            "failed_searches": 4,
        },
    )

    result = wf.research_node({})

    assert result["research_status"] == "failed"


def test_empty_results_are_reported_as_partial(monkeypatch):
    monkeypatch.setattr(
        wf,
        "research_eye_hospitals",
        lambda: {
            "results": [],
            "successful_searches": 4,
            "failed_searches": 0,
        },
    )

    result = wf.research_node({})

    assert result["research_status"] == "partial"
    assert result["search_results"] == []



from types import SimpleNamespace


def test_extractor_node_partial_when_doctor_search_fails(monkeypatch):
    disable_follow_up_research(monkeypatch)
    hospital = SimpleNamespace(
        hospital_name=SimpleNamespace(value="Test Eye Hospital"),
        doctors=[]
    )

    monkeypatch.setattr(
        wf,
        "extract_hospitals",
        lambda results: [hospital]
    )

    monkeypatch.setattr(
        wf,
        "research_doctors_for_hospital",
        lambda name, return_report=False: {
            "results": [],
            "successful_searches": 2,
            "failed_searches": 1,
        }
    )

    monkeypatch.setattr(
        wf,
        "extract_doctors_for_hospital",
        lambda name, results: []
    )

    result = wf.extractor_node({
        "search_results": [],
        "hospital_successful_searches": 4,
        "hospital_failed_searches": 0,
    })

    assert result["research_status"] == "partial"


def test_extractor_node_partial_when_all_doctor_searches_fail(monkeypatch):
    disable_follow_up_research(monkeypatch)
    hospital = SimpleNamespace(
        hospital_name=SimpleNamespace(value="Test Eye Hospital"),
        doctors=[]
    )

    monkeypatch.setattr(
        wf,
        "extract_hospitals",
        lambda results: [hospital]
    )

    monkeypatch.setattr(
        wf,
        "research_doctors_for_hospital",
        lambda name, return_report=False: {
            "results": [],
            "successful_searches": 0,
            "failed_searches": 3,
        }
    )

    monkeypatch.setattr(
        wf,
        "extract_doctors_for_hospital",
        lambda name, results: []
    )

    result = wf.extractor_node({
        "search_results": [],
        "hospital_successful_searches": 4,
        "hospital_failed_searches": 0,
    })

    assert result["research_status"] == "partial"


def test_extractor_node_preserves_status_when_no_hospitals(monkeypatch):
    disable_follow_up_research(monkeypatch)
    monkeypatch.setattr(
        wf,
        "extract_hospitals",
        lambda results: []
    )

    result = wf.extractor_node({
        "search_results": [],
        "hospital_successful_searches": 4,
        "hospital_failed_searches": 0,
    })

    assert result["research_status"] == "partial"
    assert result["hospitals"] == []
    assert result["doctor_search_results"] == []


def test_extractor_does_not_add_saved_doctors_missing_from_live_roster(
    monkeypatch,
):
    source_url = "https://example.com/warangal"
    saved_hospital = Hospital(
        hospital_name=Evidence(
            value="Test Eye Hospital",
            source_url=source_url,
        ),
        doctors=[
            Doctor(
                name=Evidence(
                    value="Dr. Previously Listed",
                    source_url=source_url,
                ),
                hospital_association=Evidence(
                    value="Test Eye Hospital",
                    source_url=source_url,
                ),
                source_urls=[source_url],
            )
        ],
    )
    current_hospital = Hospital(
        hospital_name=Evidence(
            value="Test Eye Hospital",
            source_url=source_url,
        ),
    )
    empty_report = {
        "results": [],
        "successful_searches": 0,
        "failed_searches": 0,
    }

    monkeypatch.setattr(
        wf,
        "get_all_hospitals",
        lambda: [{
            "hospital_name": "Test Eye Hospital",
            "hospital_data": saved_hospital.model_dump(mode="json"),
        }],
    )
    monkeypatch.setattr(
        wf,
        "research_missing_hospital_fields",
        lambda *args: empty_report,
    )
    monkeypatch.setattr(
        wf,
        "extract_hospitals",
        lambda results: [current_hospital],
    )
    monkeypatch.setattr(
        wf,
        "research_doctors_for_hospital",
        lambda *args, **kwargs: {
            "results": [{
                "url": source_url,
                "content": "Current branch page with no doctor roster",
            }],
            "successful_searches": 1,
            "failed_searches": 0,
        },
    )
    monkeypatch.setattr(
        wf,
        "extract_doctors_for_hospital",
        lambda *args: [],
    )
    monkeypatch.setattr(
        wf,
        "research_missing_doctor_fields",
        lambda *args: empty_report,
    )

    result = wf.extractor_node({
        "search_results": [{
            "url": source_url,
            "content": "Current hospital branch",
        }],
        "hospital_successful_searches": 1,
        "hospital_failed_searches": 0,
    })

    assert result["hospitals"][0].doctors == []
