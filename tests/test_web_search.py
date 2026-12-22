from tools import web_search
from tools.web_search import normalize_search_url


def test_normalize_search_url_removes_tracking_and_www():
    url = (
        "https://www.example.com/eye-hospital/"
        "?utm_source=google&service=eye#section"
    )

    assert normalize_search_url(url) == (
        "https://example.com/eye-hospital?service=eye"
    )


def test_normalize_search_url_rejects_invalid_url():
    assert normalize_search_url("lybrate.com/doctor") == ""


def test_search_returns_raw_page_text_and_prefers_official_domains(monkeypatch):
    seen = {}

    class FakeClient:
        def search(self, **kwargs):
            seen.update(kwargs)
            return {
                "results": [{
                    "title": "Doctor profile",
                    "url": "https://example.com/doctor",
                    "content": "short summary",
                    "raw_content": "full profile text",
                }]
            }

    monkeypatch.setattr(web_search, "get_search_client", FakeClient)

    results = web_search.search_web(
        "doctor specialization",
        preferred_domains=["example.com"],
    )

    assert results[0]["raw_content"] == "full profile text"
    assert seen["include_raw_content"] == "text"
    assert seen["include_domains"] == ["example.com"]
    assert seen["include_domains_mode"] == "prefer"
