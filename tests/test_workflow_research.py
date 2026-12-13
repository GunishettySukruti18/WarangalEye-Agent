
from workflow import workflow as wf
from types import SimpleNamespace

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


def test_empty_results_can_still_be_successful(monkeypatch):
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

    assert result["research_status"] == "successful"
    assert result["search_results"] == []



from types import SimpleNamespace


def test_extractor_node_partial_when_doctor_search_fails(monkeypatch):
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

    assert result["research_status"] == "successful"
    assert result["hospitals"] == []
    assert result["doctor_search_results"] == []
