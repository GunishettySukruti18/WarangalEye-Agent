import hashlib
import json
import sqlite3

import pytest

from database import db
from schemas.doctor import Doctor, Evidence
from schemas.hospital import Hospital
from tools import refresh_saved_data as refresh


def _make_hospital(
    name="Example Eye Hospital",
    *,
    address="Not available",
    doctors=None,
):
    source = "https://example.com/hospital"
    return Hospital(
        hospital_name=Evidence(value=name, source_url=source),
        address=Evidence(
            value=address,
            source_url=source if address != "Not available" else None,
        ),
        contact_number=Evidence(value="040 12345678", source_url=source),
        working_hours=Evidence(value="9 am to 5 pm", source_url=source),
        website=Evidence(value="https://example.com", source_url=source),
        facilities=[],
        doctors=doctors or [],
        source_urls=[source],
    )


def _create_database(path, hospitals):
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE hospitals (
            id INTEGER PRIMARY KEY,
            hospital_name TEXT NOT NULL,
            hospital_data TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    for index, hospital in enumerate(hospitals, start=1):
        data = hospital.model_dump(mode="json")
        connection.execute(
            """
            INSERT INTO hospitals
                (id, hospital_name, hospital_data, content_hash,
                 created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                index,
                hospital.hospital_name.value,
                json.dumps(data),
                db.calculate_content_hash(data),
                "2026-01-01T00:00:00+00:00",
                "2026-01-01T00:00:00+00:00",
            ),
        )
    connection.commit()
    connection.close()


def _mock_no_results(monkeypatch):
    monkeypatch.setattr(
        refresh,
        "research_missing_hospital_fields",
        lambda *_args: {
            "results": [],
            "successful_searches": 1,
            "failed_searches": 0,
        },
    )
    monkeypatch.setattr(
        refresh,
        "research_doctors_for_hospital",
        lambda *_args, **_kwargs: {
            "results": [],
            "successful_searches": 1,
            "failed_searches": 0,
        },
    )
    monkeypatch.setattr(
        refresh,
        "research_missing_doctor_fields",
        lambda *_args: {
            "results": [],
            "successful_searches": 0,
            "failed_searches": 0,
        },
    )
    monkeypatch.setattr(
        refresh,
        "extract_doctors_for_hospital",
        lambda *_args: [],
    )
    monkeypatch.setattr(
        refresh,
        "enrich_doctor_details",
        lambda doctors, _results: doctors,
    )
    monkeypatch.setattr(
        refresh,
        "validate_hospital",
        lambda *_args: {"valid": True, "errors": []},
    )


def test_dry_run_uses_snapshot_and_preserves_unavailable_values(
    tmp_path,
    monkeypatch,
):
    database_path = tmp_path / "saved.db"
    _create_database(database_path, [_make_hospital()])
    before = hashlib.sha256(database_path.read_bytes()).hexdigest()
    _mock_no_results(monkeypatch)

    plan = refresh.create_refresh_plan(database_path)

    after = hashlib.sha256(database_path.read_bytes()).hexdigest()
    assert before == after
    assert plan["proposals"] == []
    assert plan["entries"][0]["status"] == "NO_CHANGE"
    assert (
        plan["entries"][0]["updated_data"]["address"]["value"]
        == "Not available"
    )


def test_dry_run_proposes_only_missing_hospital_fields(
    tmp_path,
    monkeypatch,
):
    database_path = tmp_path / "saved.db"
    _create_database(database_path, [_make_hospital()])
    result = {
        "url": "https://example.com/hospital",
        "content": "Example Eye Hospital address: Hanamkonda, Warangal",
    }
    _mock_no_results(monkeypatch)
    monkeypatch.setattr(
        refresh,
        "research_missing_hospital_fields",
        lambda *_args: {
            "results": [result],
            "successful_searches": 1,
            "failed_searches": 0,
        },
    )
    monkeypatch.setattr(
        refresh,
        "extract_hospital_data",
        lambda _result: Hospital(
            hospital_name=Evidence(
                value="Example Eye Hospital",
                source_url=result["url"],
            ),
            address=Evidence(
                value="Hanamkonda, Warangal",
                source_url=result["url"],
            ),
        ),
    )

    plan = refresh.create_refresh_plan(database_path)

    assert len(plan["proposals"]) == 1
    updated = plan["proposals"][0]["updated_data"]
    assert updated["address"]["value"] == "Hanamkonda, Warangal"
    assert updated["contact_number"]["value"] == "040 12345678"
    assert "qualification" not in updated
    assert "qualifications" not in updated


def test_dry_run_does_not_block_safe_update_for_unchanged_legacy_error(
    tmp_path,
    monkeypatch,
):
    database_path = tmp_path / "saved.db"
    hospital = _make_hospital()
    hospital.contact_number = Evidence(
        value="unparseable legacy number",
        source_url="https://example.com/hospital",
    )
    _create_database(database_path, [hospital])
    result = {
        "url": "https://example.com/hospital",
        "content": "Example Eye Hospital address: Hanamkonda, Warangal",
    }
    _mock_no_results(monkeypatch)
    monkeypatch.setattr(
        refresh,
        "research_missing_hospital_fields",
        lambda *_args: {
            "results": [result],
            "successful_searches": 1,
            "failed_searches": 0,
        },
    )
    monkeypatch.setattr(
        refresh,
        "extract_hospital_data",
        lambda _result: Hospital(
            hospital_name=Evidence(
                value="Example Eye Hospital",
                source_url=result["url"],
            ),
            address=Evidence(
                value="Hanamkonda, Warangal",
                source_url=result["url"],
            ),
        ),
    )
    monkeypatch.setattr(
        refresh,
        "validate_hospital",
        lambda record, *_args: {
            "valid": record.contact_number.value != "unparseable legacy number",
            "errors": (
                ["Existing contact number is invalid."]
                if record.contact_number.value == "unparseable legacy number"
                else []
            ),
        },
    )

    plan = refresh.create_refresh_plan(database_path)

    assert len(plan["proposals"]) == 1
    proposal = plan["proposals"][0]
    assert proposal["updated_data"]["address"]["value"] == "Hanamkonda, Warangal"
    assert proposal["updated_data"]["contact_number"]["value"] == (
        "unparseable legacy number"
    )
    assert any(
        "Existing validation findings were unchanged" in error
        for error in proposal["errors"]
    )


def test_apply_rejects_stale_plan_without_partial_updates(
    tmp_path,
    monkeypatch,
):
    database_path = tmp_path / "saved.db"
    _create_database(database_path, [_make_hospital()])
    _mock_no_results(monkeypatch)
    plan = refresh.create_refresh_plan(database_path)
    plan["proposals"] = [{
        "id": 1,
        "status": "PROPOSED",
        "changes": ["address: Not available -> New address"],
        "updated_data": _make_hospital(
            address="New address",
        ).model_dump(mode="json"),
        "hospital_urls": ["https://example.com/hospital"],
        "doctor_urls": [],
    }]
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    connection = sqlite3.connect(database_path)
    connection.execute(
        "UPDATE hospitals SET updated_at = ? WHERE id = 1",
        ("2026-02-01T00:00:00+00:00",),
    )
    connection.commit()
    connection.close()
    updated_before = hashlib.sha256(database_path.read_bytes()).hexdigest()

    with pytest.raises(RuntimeError, match="Database changed"):
        refresh.apply_refresh_plan(plan_path, database_path)

    assert (
        hashlib.sha256(database_path.read_bytes()).hexdigest()
        == updated_before
    )


def test_apply_updates_existing_record_without_inserting_or_adding_legacy_fields(
    tmp_path,
    monkeypatch,
):
    database_path = tmp_path / "saved.db"
    original = _make_hospital()
    _create_database(database_path, [original])
    _mock_no_results(monkeypatch)
    plan = refresh.create_refresh_plan(database_path)
    updated = _make_hospital(address="New address")
    plan["proposals"] = [{
        "id": 1,
        "status": "PROPOSED",
        "changes": ["address: Not available -> New address"],
        "updated_data": updated.model_dump(mode="json"),
        "hospital_urls": ["https://example.com/hospital"],
        "doctor_urls": [],
    }]
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")

    assert refresh.apply_refresh_plan(plan_path, database_path) == 1

    connection = sqlite3.connect(database_path)
    count, data_json = connection.execute(
        "SELECT COUNT(*), hospital_data FROM hospitals"
    ).fetchone()
    connection.close()
    saved_data = json.loads(data_json)
    assert count == 1
    assert saved_data["address"]["value"] == "New address"
    assert saved_data["contact_number"]["value"] == "040 12345678"
    assert "qualification" not in saved_data
    assert "qualifications" not in saved_data


def test_apply_rejects_duplicate_doctor_identities(tmp_path, monkeypatch):
    database_path = tmp_path / "saved.db"
    _create_database(database_path, [_make_hospital()])
    _mock_no_results(monkeypatch)
    plan = refresh.create_refresh_plan(database_path)
    branch_url = "https://example.com/hospital"
    duplicate_doctors = [
        Doctor(
            name=Evidence(value=name, source_url=branch_url),
            hospital_association=Evidence(
                value="Example Eye Hospital",
                source_url=branch_url,
            ),
            source_urls=[branch_url],
        )
        for name in ("Dr. Example", "Dr Example")
    ]
    candidate = _make_hospital(doctors=duplicate_doctors)
    plan["proposals"] = [{
        "id": 1,
        "status": "PROPOSED",
        "changes": ["doctor added: Dr. Example"],
        "updated_data": candidate.model_dump(mode="json"),
        "hospital_urls": [branch_url],
        "doctor_urls": [branch_url],
    }]
    plan_path = tmp_path / "plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    before = hashlib.sha256(database_path.read_bytes()).hexdigest()

    with pytest.raises(ValueError, match="Duplicate doctor identities"):
        refresh.apply_refresh_plan(plan_path, database_path)

    assert hashlib.sha256(database_path.read_bytes()).hexdigest() == before


def test_sharat_roster_failure_withholds_doctor_enrichment(
    tmp_path,
    monkeypatch,
):
    branch_url = (
        "https://www.maxivisioneyehospital.com/branches/warangal"
    )
    doctor = Doctor(
        name=Evidence(value="Dr. Example", source_url=branch_url),
        hospital_association=Evidence(
            value="Sharat Maxivision, Warangal",
            source_url=branch_url,
        ),
        source_urls=[branch_url],
    )
    hospital = _make_hospital(
        name="Sharat Maxivision Super Speciality Eye Hospitals",
        doctors=[doctor],
    )
    database_path = tmp_path / "saved.db"
    _create_database(database_path, [hospital])
    _mock_no_results(monkeypatch)
    monkeypatch.setattr(
        refresh,
        "research_missing_doctor_fields",
        lambda *_args: {
            "results": [{"url": "https://maxivisioneyehospital.com/dr-example"}],
            "successful_searches": 1,
            "failed_searches": 0,
        },
    )

    def add_unverified_specialization(doctors, _results):
        doctors[0].specialization = Evidence(
            value="Unverified specialization",
            source_url="https://maxivisioneyehospital.com/dr-example",
        )
        return doctors

    monkeypatch.setattr(
        refresh,
        "enrich_doctor_details",
        add_unverified_specialization,
    )
    monkeypatch.setattr(db, "get_verified_branch_doctors", lambda _hospital: None)

    plan = refresh.create_refresh_plan(database_path)

    assert plan["proposals"] == []
    assert "Doctor changes withheld" in plan["entries"][0]["errors"][0]
    assert (
        plan["entries"][0]["updated_data"]["doctors"][0]
        ["specialization"]["value"]
        == "Not available"
    )
    assert plan["entries"][0]["review_only_findings"] == [{
        "doctor": "Dr. Example",
        "field": "specialization",
        "value": "Unverified specialization",
        "source_url": "https://maxivisioneyehospital.com/dr-example",
    }]


def test_sharat_branch_evidence_survives_unapproved_profile_link(
    tmp_path,
    monkeypatch,
):
    branch_url = (
        "https://www.maxivisioneyehospital.com/branches/warangal"
    )
    profile_url = "https://www.maxivisioneyehospital.com/doctors/example"
    existing_doctor = Doctor(
        name=Evidence(value="Dr. Example", source_url=branch_url),
        hospital_association=Evidence(
            value="Sharat Maxivision, Warangal",
            source_url=branch_url,
        ),
        source_urls=[branch_url],
    )
    hospital = _make_hospital(
        name="Sharat Maxivision Super Speciality Eye Hospitals",
        doctors=[existing_doctor],
    )
    database_path = tmp_path / "saved.db"
    _create_database(database_path, [hospital])
    _mock_no_results(monkeypatch)
    monkeypatch.setattr(
        refresh,
        "research_doctors_for_hospital",
        lambda *_args, **_kwargs: {
            "results": [{"url": branch_url}],
            "successful_searches": 1,
            "failed_searches": 0,
        },
    )
    branch_doctor = Doctor(
        name=Evidence(value="Dr. Example", source_url=branch_url),
        specialization=Evidence(
            value="Cataract specialist",
            source_url=branch_url,
        ),
        hospital_association=Evidence(
            value="Sharat Maxivision, Warangal",
            source_url=branch_url,
        ),
        source_urls=[branch_url, profile_url],
    )
    monkeypatch.setattr(
        refresh,
        "extract_doctors_for_hospital",
        lambda *_args: [branch_doctor],
    )

    plan = refresh.create_refresh_plan(database_path)

    assert len(plan["proposals"]) == 1
    saved_doctor = plan["proposals"][0]["updated_data"]["doctors"][0]
    assert saved_doctor["specialization"]["value"] == "Cataract specialist"
    assert saved_doctor["specialization"]["source_url"] == branch_url
    assert saved_doctor["source_urls"] == [branch_url]
