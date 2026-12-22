import hashlib
import json
import sqlite3

import pytest

from database.db import create_verified_backup


def create_database(path):
    connection = sqlite3.connect(path)
    try:
        connection.execute("CREATE TABLE sample (value TEXT NOT NULL)")
        connection.execute("INSERT INTO sample VALUES ('verified')")
        connection.commit()
    finally:
        connection.close()


def test_verified_backup_uses_sqlite_backup_and_checksum(tmp_path):
    source = tmp_path / "source.db"
    destination = tmp_path / "backups" / "copy.db"
    create_database(source)

    metadata = create_verified_backup(source, destination)
    checksum_path = tmp_path / "backups" / "copy.db.sha256.json"

    connection = sqlite3.connect(destination)
    try:
        assert connection.execute("PRAGMA integrity_check").fetchone() == (
            "ok",
        )
        assert connection.execute(
            "SELECT value FROM sample"
        ).fetchone() == ("verified",)
    finally:
        connection.close()

    saved_metadata = json.loads(checksum_path.read_text(encoding="utf-8"))
    assert saved_metadata == metadata
    assert metadata["sha256"] == hashlib.sha256(
        destination.read_bytes()
    ).hexdigest()


def test_verified_backup_refuses_to_overwrite_existing_backup(tmp_path):
    source = tmp_path / "source.db"
    destination = tmp_path / "copy.db"
    create_database(source)
    destination.write_bytes(b"existing verified backup")

    with pytest.raises(FileExistsError):
        create_verified_backup(source, destination)

    assert destination.read_bytes() == b"existing verified backup"


def test_corrupt_source_does_not_publish_backup(tmp_path):
    source = tmp_path / "corrupt.db"
    destination = tmp_path / "copy.db"
    source.write_bytes(b"not a sqlite database")

    with pytest.raises(sqlite3.DatabaseError):
        create_verified_backup(source, destination)

    assert not destination.exists()
    assert not (tmp_path / "copy.db.sha256.json").exists()
