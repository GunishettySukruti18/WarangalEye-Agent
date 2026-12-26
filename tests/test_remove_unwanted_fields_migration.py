import copy
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from database import migrate_remove_unwanted_fields as migration
from database.db import calculate_content_hash


def connect(path):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def create_database(path, records):
    connection = connect(path)
    try:
        connection.execute(
            """
            CREATE TABLE hospitals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hospital_name TEXT NOT NULL,
                hospital_data TEXT NOT NULL,
                content_hash TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        for name, data in records:
            connection.execute(
                """
                INSERT INTO hospitals (
                    hospital_name, hospital_data, content_hash,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    name,
                    json.dumps(data, ensure_ascii=False),
                    calculate_content_hash(data),
                    "2026-01-01T00:00:00+00:00",
                    "2026-01-02T00:00:00+00:00",
                ),
            )
        connection.commit()
    finally:
        connection.close()


def sample_record(name="Example Eye Hospital"):
    return {
        "hospital_name": {
            "value": name,
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        },
        "address": {
            "value": "Warangal",
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        },
        "contact_number": {
            "value": "9876543210",
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        },
        "website": {
            "value": "https://example.com",
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        },
        "working_hours": {
            "value": "Weekdays",
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        },
        "facilities": [
            {
                "value": "Diagnostic services",
                "source_url": "https://example.com/hospital",
                "confidence": "high",
            }
        ],
        "google_maps_link": {
            "value": "https://maps.example",
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        },
        "appointment_booking_link": {
            "value": "https://example.com/book",
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        },
        "rating": {
            "value": "4.5",
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        },
        "rating_reviews": {
            "value": "Reviews",
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        },
        "emergency_services": {
            "value": "Not available",
            "source_url": None,
            "confidence": "low",
        },
        "doctors": [
            {
                "name": {
                    "value": "Dr. Example",
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
                "specialization": {
                    "value": "Ophthalmology",
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
                "experience": {
                    "value": "10 years",
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
                "hospital_association": {
                    "value": name,
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
                "consultation_timings": {
                    "value": "Weekdays",
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
                "source_urls": ["https://example.com/doctor"],
                "qualification": {
                    "value": "MBBS",
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
                "booking_link": {
                    "value": "https://example.com/doctor/book",
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
                "consultation_fee": {
                    "value": "500",
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
                "unrelated_doctor_property": {
                    "qualification": "keep nested unrelated value"
                },
            }
        ],
        "source_urls": ["https://example.com/hospital"],
        "last_verified": "2026-01-02",
        "unrelated_hospital_property": {
            "rating": "keep nested unrelated value"
        },
    }


def configure_temporary_active_pair(
    tmp_path,
    monkeypatch,
    *,
    backup_record=None,
):
    active_path = tmp_path / "active.db"
    backup_path = tmp_path / "authorized_backup.db"
    active_record = sample_record()
    create_database(active_path, [("Example Eye Hospital", active_record)])
    if backup_record is None:
        shutil.copy2(active_path, backup_path)
    else:
        create_database(
            backup_path,
            [(backup_record["hospital_name"]["value"], backup_record)],
        )

    backup_sha256 = hashlib.sha256(backup_path.read_bytes()).hexdigest()
    monkeypatch.setattr(
        migration,
        "ACTIVE_DATABASE_PATH",
        active_path.resolve(),
    )
    monkeypatch.setattr(
        migration,
        "AUTHORIZED_BACKUP_PATH",
        backup_path.resolve(),
    )
    monkeypatch.setattr(
        migration,
        "AUTHORIZED_BACKUP_SHA256",
        backup_sha256,
    )
    return active_path, backup_path, backup_sha256


def test_migration_removes_only_target_keys_and_preserves_data(tmp_path):
    database_path = tmp_path / "temporary.db"
    original = sample_record()
    create_database(database_path, [("Example Eye Hospital", original)])
    expected = copy.deepcopy(original)
    for field in migration.HOSPITAL_FIELDS_TO_REMOVE:
        expected.pop(field, None)
    for doctor in expected.get("doctors", []):
        for field in migration.DOCTOR_FIELDS_TO_REMOVE:
            doctor.pop(field, None)

    result = migration.migrate_database(database_path)

    connection = connect(database_path)
    try:
        row = connection.execute(
            "SELECT id,hospital_name,hospital_data,content_hash,"
            "created_at,updated_at FROM hospitals"
        ).fetchone()
        migrated = json.loads(row["hospital_data"])
        assert connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0] == "ok"
    finally:
        connection.close()

    assert result["integrity_check"] == "ok"
    assert result["hospital_count"] == 1
    assert result["doctor_count"] == 1
    assert result["updated_rows"] == 1
    assert migrated == expected
    assert row["hospital_name"] == "Example Eye Hospital"
    assert row["created_at"] == "2026-01-01T00:00:00+00:00"
    assert row["updated_at"] == "2026-01-02T00:00:00+00:00"
    assert row["content_hash"] == calculate_content_hash(migrated)
    assert result["removed_key_counts"] == {
        "google_maps_link": 1,
        "appointment_booking_link": 1,
        "rating": 1,
        "rating_reviews": 1,
        "emergency_services": 1,
        "qualification": 1,
        "booking_link": 1,
        "consultation_fee": 1,
    }
    assert migrated["doctors"][0]["unrelated_doctor_property"] == {
        "qualification": "keep nested unrelated value"
    }
    assert migrated["unrelated_hospital_property"] == {
        "rating": "keep nested unrelated value"
    }


def test_migration_is_idempotent(tmp_path):
    database_path = tmp_path / "temporary.db"
    create_database(
        database_path,
        [("Example Eye Hospital", sample_record())],
    )

    migration.migrate_database(database_path)
    second_result = migration.migrate_database(database_path)

    assert second_result["updated_rows"] == 0
    assert not any(second_result["removed_key_counts"].values())


def test_script_direct_invocation_previews_without_writing(tmp_path):
    database_path = tmp_path / "temporary.db"
    create_database(
        database_path,
        [("Example Eye Hospital", sample_record())],
    )
    before_hash = hashlib.sha256(database_path.read_bytes()).hexdigest()
    script_path = (
        Path(__file__).resolve().parents[1]
        / "database"
        / "migrate_remove_unwanted_fields.py"
    )

    completed = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "--database",
            str(database_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert '"hospital_count": 1' in completed.stdout
    assert hashlib.sha256(database_path.read_bytes()).hexdigest() == before_hash


def test_migration_rolls_back_all_rows_on_invalid_json(tmp_path):
    database_path = tmp_path / "temporary.db"
    create_database(
        database_path,
        [("First Hospital", sample_record("First Hospital"))],
    )
    connection = connect(database_path)
    try:
        connection.execute(
            """
            INSERT INTO hospitals (
                hospital_name, hospital_data, content_hash,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "Malformed Hospital",
                "{invalid json",
                "unchanged hash",
                "2026-01-01T00:00:00+00:00",
                "2026-01-02T00:00:00+00:00",
            ),
        )
        connection.commit()
        first_before = connection.execute(
            "SELECT hospital_data,content_hash FROM hospitals WHERE id=1"
        ).fetchone()
    finally:
        connection.close()

    with pytest.raises(json.JSONDecodeError):
        migration.migrate_database(database_path)

    connection = connect(database_path)
    try:
        first_after = connection.execute(
            "SELECT hospital_data,content_hash FROM hospitals WHERE id=1"
        ).fetchone()
        assert first_after == first_before
        assert connection.execute(
            "SELECT COUNT(*) FROM hospitals"
        ).fetchone()[0] == 2
    finally:
        connection.close()


def test_cli_requires_explicit_active_migration_flag(
    tmp_path,
    monkeypatch,
    capsys,
):
    active_path, _, _ = configure_temporary_active_pair(
        tmp_path,
        monkeypatch,
    )
    before_hash = hashlib.sha256(active_path.read_bytes()).hexdigest()
    monkeypatch.setattr(
        migration.sys,
        "argv",
        [
            "migrate_remove_unwanted_fields",
            "--database",
            str(active_path),
            "--apply",
        ],
    )

    with pytest.raises(SystemExit) as error:
        migration.main()

    assert error.value.code == 2
    assert "--active-migration" in capsys.readouterr().err
    assert hashlib.sha256(active_path.read_bytes()).hexdigest() == before_hash


def test_cli_requires_apply_and_backup_arguments_for_active_migration(
    tmp_path,
    monkeypatch,
    capsys,
):
    active_path, backup_path, backup_sha256 = (
        configure_temporary_active_pair(tmp_path, monkeypatch)
    )
    base_args = [
        "migrate_remove_unwanted_fields",
        "--database",
        str(active_path),
        "--active-migration",
    ]

    monkeypatch.setattr(
        migration.sys,
        "argv",
        base_args + [
            "--verified-backup",
            str(backup_path),
            "--backup-sha256",
            backup_sha256,
        ],
    )
    with pytest.raises(SystemExit) as error:
        migration.main()
    assert error.value.code == 2
    assert "--apply" in capsys.readouterr().err

    monkeypatch.setattr(
        migration.sys,
        "argv",
        base_args + ["--apply"],
    )
    with pytest.raises(SystemExit) as error:
        migration.main()
    assert error.value.code == 2
    assert "--verified-backup" in capsys.readouterr().err


def test_active_migration_api_requires_explicit_flag_and_backup(
    tmp_path,
    monkeypatch,
):
    active_path, _, _ = configure_temporary_active_pair(
        tmp_path,
        monkeypatch,
    )
    before_hash = hashlib.sha256(active_path.read_bytes()).hexdigest()

    with pytest.raises(ValueError, match="explicit authorization"):
        migration.migrate_database(active_path)
    with pytest.raises(ValueError, match="requires --verified-backup"):
        migration.migrate_database(
            active_path,
            apply=True,
            active_migration=True,
        )
    with pytest.raises(ValueError, match="requires explicit --apply"):
        migration.migrate_database(
            active_path,
            active_migration=True,
            verified_backup_path=migration.AUTHORIZED_BACKUP_PATH,
            backup_sha256=migration.AUTHORIZED_BACKUP_SHA256,
        )

    assert hashlib.sha256(active_path.read_bytes()).hexdigest() == before_hash


def test_active_migration_rejects_incorrect_backup_path_or_hash(
    tmp_path,
    monkeypatch,
):
    active_path, backup_path, backup_sha256 = (
        configure_temporary_active_pair(tmp_path, monkeypatch)
    )
    wrong_backup = tmp_path / "wrong_backup.db"
    shutil.copy2(backup_path, wrong_backup)
    before_hash = hashlib.sha256(active_path.read_bytes()).hexdigest()

    with pytest.raises(ValueError, match="does not match"):
        migration.migrate_database(
            active_path,
            apply=True,
            active_migration=True,
            verified_backup_path=wrong_backup,
            backup_sha256=backup_sha256,
        )
    with pytest.raises(ValueError, match="Supplied backup SHA-256"):
        migration.migrate_database(
            active_path,
            apply=True,
            active_migration=True,
            verified_backup_path=backup_path,
            backup_sha256="0" * 64,
        )

    assert hashlib.sha256(active_path.read_bytes()).hexdigest() == before_hash


def test_active_migration_rejects_backup_file_hash_mismatch(
    tmp_path,
    monkeypatch,
):
    active_path, backup_path, _ = configure_temporary_active_pair(
        tmp_path,
        monkeypatch,
    )
    monkeypatch.setattr(
        migration,
        "AUTHORIZED_BACKUP_SHA256",
        "0" * 64,
    )
    before_hash = hashlib.sha256(active_path.read_bytes()).hexdigest()

    with pytest.raises(RuntimeError, match="backup SHA-256"):
        migration.migrate_database(
            active_path,
            apply=True,
            active_migration=True,
            verified_backup_path=backup_path,
            backup_sha256="0" * 64,
        )

    assert hashlib.sha256(active_path.read_bytes()).hexdigest() == before_hash


def test_active_migration_rejects_mismatched_backup_contents(
    tmp_path,
    monkeypatch,
):
    different_record = sample_record("Different Hospital")
    active_path, _, backup_sha256 = configure_temporary_active_pair(
        tmp_path,
        monkeypatch,
        backup_record=different_record,
    )
    before_hash = hashlib.sha256(active_path.read_bytes()).hexdigest()

    with pytest.raises(RuntimeError, match="do not match"):
        migration.migrate_database(
            active_path,
            apply=True,
            active_migration=True,
            verified_backup_path=migration.AUTHORIZED_BACKUP_PATH,
            backup_sha256=backup_sha256,
        )

    assert hashlib.sha256(active_path.read_bytes()).hexdigest() == before_hash


def test_active_migration_rejects_backup_schema_mismatch(
    tmp_path,
    monkeypatch,
):
    active_path, backup_path, _ = configure_temporary_active_pair(
        tmp_path,
        monkeypatch,
    )
    connection = connect(backup_path)
    try:
        connection.execute(
            "ALTER TABLE hospitals ADD COLUMN unexpected TEXT"
        )
        connection.commit()
    finally:
        connection.close()

    backup_sha256 = hashlib.sha256(backup_path.read_bytes()).hexdigest()
    monkeypatch.setattr(
        migration,
        "AUTHORIZED_BACKUP_SHA256",
        backup_sha256,
    )
    before_hash = hashlib.sha256(active_path.read_bytes()).hexdigest()

    with pytest.raises(RuntimeError, match="schema does not match"):
        migration.migrate_database(
            active_path,
            apply=True,
            active_migration=True,
            verified_backup_path=backup_path,
            backup_sha256=backup_sha256,
        )

    assert hashlib.sha256(active_path.read_bytes()).hexdigest() == before_hash


def test_migration_refuses_authorized_backup_and_resolved_alias(
    tmp_path,
    monkeypatch,
):
    _, backup_path, _ = configure_temporary_active_pair(
        tmp_path,
        monkeypatch,
    )
    alias_directory = tmp_path / "alias"
    alias_directory.mkdir()
    backup_alias = alias_directory / ".." / backup_path.name

    with pytest.raises(ValueError, match="backup"):
        migration.migrate_database(backup_path)
    with pytest.raises(ValueError, match="backup"):
        migration.migrate_database(backup_alias)


def test_authorized_active_migration_works_only_with_temporary_databases(
    tmp_path,
    monkeypatch,
):
    active_path, backup_path, backup_sha256 = (
        configure_temporary_active_pair(tmp_path, monkeypatch)
    )

    result = migration.migrate_database(
        active_path,
        apply=True,
        active_migration=True,
        verified_backup_path=backup_path,
        backup_sha256=backup_sha256,
    )

    connection = connect(active_path)
    try:
        row = connection.execute(
            "SELECT hospital_data,content_hash FROM hospitals"
        ).fetchone()
        migrated = json.loads(row["hospital_data"])
        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]
    finally:
        connection.close()

    assert result["integrity_check"] == "ok"
    assert result["hospital_count"] == 1
    assert result["doctor_count"] == 1
    assert result["verified_backup_sha256"] == backup_sha256
    assert integrity == "ok"
    assert not any(
        field in migrated
        for field in migration.HOSPITAL_FIELDS_TO_REMOVE
    )
    assert not any(
        field in migrated["doctors"][0]
        for field in migration.DOCTOR_FIELDS_TO_REMOVE
    )
    assert row["content_hash"] == calculate_content_hash(migrated)
