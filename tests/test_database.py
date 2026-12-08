from database import db
from schemas.doctor import Evidence
from schemas.hospital import Hospital


def test_get_all_hospitals_returns_saved_records(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "test.db")
    db.initialize_database()

    hospital = Hospital(
        hospital_name=Evidence(
            value="Example Eye Hospital",
            source_url="https://example.com",
            confidence="high"
        )
    )
    db.save_hospital(hospital)

    records = db.get_all_hospitals()

    assert len(records) == 1
    assert records[0]["hospital_name"] == "Example Eye Hospital"
    assert (
        records[0]["hospital_data"]["hospital_name"]["value"]
        == "Example Eye Hospital"
    )
