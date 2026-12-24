from pathlib import Path

import pytest

from agents.writer import generate_email_digest
from database import db
from schemas.doctor import Doctor, Evidence
from schemas.hospital import Hospital
from workflow import workflow as wf


BRANCH_URL = "https://www.maxivisioneyehospital.com/branches/warangal"


def make_hospital():
    return Hospital(
        hospital_name=Evidence(
            value="Sharat Maxivision, Warangal",
            source_url=BRANCH_URL,
            confidence="high",
        ),
        address=Evidence(
            value="Warangal, Telangana",
            source_url=BRANCH_URL,
            confidence="high",
        ),
        website=Evidence(
            value="https://www.maxivisioneyehospital.com",
            source_url=BRANCH_URL,
            confidence="high",
        ),
        doctors=[
            Doctor(
                name=Evidence(
                    value="Dr. Test Ophthalmologist",
                    source_url=BRANCH_URL,
                    confidence="high",
                ),
                hospital_association=Evidence(
                    value="Sharat Maxivision, Warangal",
                    source_url=BRANCH_URL,
                    confidence="high",
                ),
                source_urls=[BRANCH_URL],
            )
        ],
        source_urls=[BRANCH_URL],
    )


def run_safe_graph(
    tmp_path,
    monkeypatch,
    report,
    extracted_hospitals,
    force_invalid=False,
):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "workflow.db")
    monkeypatch.chdir(tmp_path)

    node_order = []
    writer_hospitals = []
    sent_messages = []

    originals = {
        name: getattr(wf, f"{name}_node")
        for name in (
            "research",
            "extractor",
            "validator",
            "change_detector",
            "database",
            "writer",
            "sender",
        )
    }

    for name in (
        "research",
        "extractor",
        "validator",
        "change_detector",
        "database",
        "writer",
        "sender",
    ):
        original = originals[name]

        def make_wrapper(node_name, node):
            def wrapper(state):
                node_order.append(node_name)
                return node(state)
            return wrapper

        monkeypatch.setattr(
            wf,
            f"{name}_node",
            make_wrapper(name, original),
        )

    monkeypatch.setattr(
        wf,
        "research_eye_hospitals",
        lambda: report,
    )

    monkeypatch.setattr(
        wf,
        "extract_hospitals",
        lambda results: list(extracted_hospitals),
    )

    doctor_report = {
        "results": [{
            "title": "Warangal branch",
            "url": BRANCH_URL,
            "content": "Official branch doctor",
        }],
        "successful_searches": 3,
        "failed_searches": 0,
    }
    monkeypatch.setattr(
        wf,
        "research_doctors_for_hospital",
        lambda name, return_report=False: doctor_report,
    )
    empty_report = {
        "results": [],
        "successful_searches": 0,
        "failed_searches": 0,
    }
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

    monkeypatch.setattr(
        wf,
        "extract_doctors_for_hospital",
        lambda name, results: (
            make_hospital().doctors if extracted_hospitals else []
        ),
    )
    if force_invalid:
        monkeypatch.setattr(
            wf,
            "validate_hospital",
            lambda *args: {
                "valid": False,
                "errors": ["Rejected in integration test."],
            },
        )

    monkeypatch.setattr(
        wf,
        "detect_hospital_changes",
        lambda hospital: {
            "status": "NEW",
            "hospital_name": hospital.hospital_name.value,
            "changes": ["New hospital discovered."],
        },
    )

    real_writer = generate_email_digest

    def mock_writer(hospitals, changes, fresh_hospital_names=None,
                    research_status="successful"):
        writer_hospitals.extend(hospitals)
        return real_writer(
            hospitals,
            changes,
            fresh_hospital_names,
            research_status,
        )

    monkeypatch.setattr(wf, "generate_email_digest", mock_writer)
    monkeypatch.setattr(
        wf,
        "send_email",
        lambda html: sent_messages.append(html) or True,
    )

    result = wf.build_workflow().invoke({
        "email_enabled": True,
        "allow_partial_email": True,
    })

    return result, node_order, writer_hospitals, sent_messages


def test_complete_workflow_success_is_mocked(tmp_path, monkeypatch):
    report = {
        "results": [{
            "title": "Official Warangal branch",
            "url": BRANCH_URL,
            "content": "Warangal eye hospital",
        }],
        "successful_searches": 4,
        "failed_searches": 0,
    }

    result, order, writer_hospitals, sent = run_safe_graph(
        tmp_path,
        monkeypatch,
        report,
        [make_hospital()],
    )

    assert order == [
        "research",
        "extractor",
        "validator",
        "change_detector",
        "database",
        "writer",
        "sender",
    ]
    assert result["email_sent"] is True
    assert len(writer_hospitals) >= 1
    assert writer_hospitals[0].hospital_name.value == (
        "Sharat Maxivision, Warangal"
    )
    assert writer_hospitals[0].doctors
    assert len(sent) == 1
    assert db.DATABASE_PATH == tmp_path / "workflow.db"


def test_successful_digest_excludes_saved_only_hospitals(
    tmp_path,
    monkeypatch,
):
    database_path = tmp_path / "workflow.db"
    monkeypatch.setattr(db, "DATABASE_PATH", database_path)
    db.initialize_database()
    saved_only = make_hospital()
    saved_only.hospital_name = saved_only.hospital_name.model_copy(
        update={"value": "Saved Only Eye Hospital"},
    )
    db.save_hospital(saved_only)

    report = {
        "results": [{
            "title": "Official Warangal branch",
            "url": BRANCH_URL,
            "content": "Warangal eye hospital",
        }],
        "successful_searches": 4,
        "failed_searches": 0,
    }

    result, _, writer_hospitals, sent = run_safe_graph(
        tmp_path,
        monkeypatch,
        report,
        [make_hospital()],
    )

    assert result["research_status"] == "successful"
    assert [
        hospital.hospital_name.value for hospital in writer_hospitals
    ] == ["Sharat Maxivision, Warangal"]
    assert "Saved Only Eye Hospital" not in result["html_content"]
    assert len(sent) == 1


def test_complete_workflow_empty_research_is_not_successful(tmp_path, monkeypatch):
    report = {
        "results": [],
        "successful_searches": 0,
        "failed_searches": 0,
    }

    result, order, writer_hospitals, sent = run_safe_graph(
        tmp_path,
        monkeypatch,
        report,
        [],
    )

    assert result["research_status"] == "failed"
    assert writer_hospitals == []
    assert sent == []
    assert result["email_sent"] is False
    assert "could not be completed successfully" in result["html_content"]


def test_complete_workflow_failed_research_has_failed_notice(tmp_path, monkeypatch):
    report = {
        "results": [],
        "successful_searches": 0,
        "failed_searches": 4,
    }

    result, order, writer_hospitals, sent = run_safe_graph(
        tmp_path,
        monkeypatch,
        report,
        [],
    )

    assert result["research_status"] == "failed"
    assert sent == []
    assert result["email_sent"] is False
    assert "could not be completed successfully" in result["html_content"]
    assert "Today's research completed successfully" not in (
        result["html_content"]
    )


def test_partial_research_delivers_only_when_policy_allows(tmp_path, monkeypatch):
    report = {
        "results": [{
            "title": "Official Warangal branch",
            "url": BRANCH_URL,
            "content": "Warangal eye hospital",
        }],
        "successful_searches": 3,
        "failed_searches": 1,
    }

    result, _, _, sent = run_safe_graph(
        tmp_path,
        monkeypatch,
        report,
        [make_hospital()],
    )

    assert result["research_status"] == "partial"
    assert result["email_status"] == "sent"
    assert len(sent) == 1
    assert "partially completed" in result["html_content"]


def test_partial_research_is_withheld_when_policy_is_disabled(monkeypatch):
    calls = []
    monkeypatch.setattr(
        wf,
        "send_email",
        lambda html: calls.append(html) or True,
    )

    result = wf.sender_node({
        "research_status": "partial",
        "valid_hospitals": [make_hospital()],
        "email_enabled": True,
        "allow_partial_email": False,
        "html_content": "<p>partial</p>",
    })

    assert result == {"email_sent": False, "email_status": "withheld"}
    assert calls == []


def test_entirely_invalid_extraction_is_withheld(tmp_path, monkeypatch):
    report = {
        "results": [{
            "title": "Potential hospital",
            "url": BRANCH_URL,
            "content": "potential hospital source",
        }],
        "successful_searches": 4,
        "failed_searches": 0,
    }

    result, _, writer_hospitals, sent = run_safe_graph(
        tmp_path,
        monkeypatch,
        report,
        [make_hospital()],
        force_invalid=True,
    )

    assert result["research_status"] == "failed"
    assert writer_hospitals == []
    assert sent == []
    assert result["email_status"] == "withheld"


def test_manual_dispatch_requires_explicit_authorization():
    assert not wf.email_delivery_enabled(
        "workflow_dispatch",
        dry_run=True,
        authorize_production=True,
    )
    assert not wf.email_delivery_enabled(
        "workflow_dispatch",
        dry_run=False,
        authorize_production=False,
    )
    assert wf.email_delivery_enabled(
        "workflow_dispatch",
        dry_run=False,
        authorize_production=True,
    )
    assert wf.email_delivery_enabled(
        "schedule",
        dry_run=True,
        authorize_production=False,
    )


def test_writer_uses_committed_digest_without_overwriting(
    tmp_path,
    monkeypatch,
):
    monkeypatch.chdir(tmp_path)
    committed_html = "<html><body>Updated digest</body></html>"
    digest_path = tmp_path / "daily_digest.html"
    digest_path.write_text(committed_html, encoding="utf-8")
    monkeypatch.setattr(
        wf,
        "generate_email_digest",
        lambda *args, **kwargs: pytest.fail(
            "Committed HTML should be used instead of regeneration."
        ),
    )

    result = wf.writer_node({
        "use_committed_digest": True,
        "digest_hospitals": [],
        "changes": [],
        "fresh_hospital_names": [],
    })

    assert result["html_content"] == committed_html
    assert digest_path.read_text(encoding="utf-8") == committed_html


def test_writer_rejects_empty_committed_digest(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "daily_digest.html").write_text("", encoding="utf-8")

    with pytest.raises(ValueError, match="daily_digest.html is empty"):
        wf.writer_node({
            "use_committed_digest": True,
            "digest_hospitals": [],
            "changes": [],
            "fresh_hospital_names": [],
        })


def test_sender_withholds_failed_or_empty_research(monkeypatch):
    calls = []
    monkeypatch.setattr(
        wf,
        "send_email",
        lambda html: calls.append(html) or True,
    )

    result = wf.sender_node({
        "research_status": "failed",
        "valid_hospitals": [],
        "email_enabled": True,
        "allow_partial_email": True,
        "html_content": "<p>failed</p>",
    })

    assert result == {"email_sent": False, "email_status": "withheld"}
    assert calls == []


def test_dry_run_never_calls_sender(monkeypatch):
    calls = []
    monkeypatch.setattr(
        wf,
        "send_email",
        lambda html: calls.append(html) or True,
    )

    result = wf.sender_node({
        "research_status": "successful",
        "valid_hospitals": [make_hospital()],
        "email_enabled": False,
        "allow_partial_email": True,
        "html_content": "<p>dry run</p>",
    })

    assert result == {"email_sent": False, "email_status": "dry_run"}
    assert calls == []
