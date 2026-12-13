from database import db
from schemas.doctor import Evidence, Doctor
from schemas.hospital import Hospital

def make_hospital(address="Warangal"):
    return Hospital(
        hospital_name=Evidence(
            value="Example Eye Hospital",
            source_url="https://example.com",
            confidence="high",
        ),
        address=Evidence(
            value=address,
            source_url="https://example.com",
            confidence="high",
        ),
    )


def test_new_hospital_returns_new_status(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "test.db")
    db.initialize_database()

    result = db.save_hospital(make_hospital())

    assert result["status"] == "NEW"
    assert result["roster_verified"] is None


def test_identical_hospital_returns_no_change(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "test.db")
    db.initialize_database()

    hospital = make_hospital()

    db.save_hospital(hospital)

    before = db.get_all_hospitals()[0]["updated_at"]

    result = db.save_hospital(make_hospital())

    after = db.get_all_hospitals()[0]["updated_at"]

    assert result["status"] == "NO_CHANGE"
    assert before == after


def test_changed_hospital_returns_updated_status(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "test.db")
    db.initialize_database()

    db.save_hospital(make_hospital())

    result = db.save_hospital(
        make_hospital(address="Hanamkonda, Warangal")
    )

    assert result["status"] == "UPDATED"

    records = db.get_all_hospitals()

    assert (
        records[0]["hospital_data"]["address"]["value"]
        == "Hanamkonda, Warangal"
    )

def test_unverified_official_roster_returns_false(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "test.db")
    db.initialize_database()

    hospital = Hospital(
        hospital_name=Evidence(
            value="Centre For Sight, Warangal",
            source_url="https://www.centreforsight.net/eye-hospitals-in-india/warangal",
            confidence="high",
        )
    )

    result = db.save_hospital(hospital)

    assert result["status"] == "NEW"
    assert result["roster_verified"] is False


def test_verified_official_roster_returns_true(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "test.db")
    db.initialize_database()

    branch_url = (
        "https://www.centreforsight.net/"
        "eye-hospitals-in-india/warangal"
    )

    doctor = Doctor(
        name=Evidence(
            value="Dr. Example Ophthalmologist",
            source_url=branch_url,
            confidence="high",
        ),
        hospital_association=Evidence(
            value="Centre For Sight, Warangal",
            source_url=branch_url,
            confidence="high",
        ),
        source_urls=[branch_url],
    )

    hospital = Hospital(
        hospital_name=Evidence(
            value="Centre For Sight, Warangal",
            source_url=branch_url,
            confidence="high",
        ),
        doctors=[doctor],
    )

    result = db.save_hospital(hospital)

    assert result["status"] == "NEW"
    assert result["roster_verified"] is True

    records = db.get_all_hospitals()

    assert len(records[0]["hospital_data"]["doctors"]) == 1

def test_verified_sharat_roster_is_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "test.db")
    db.initialize_database()

    branch_url = (
        "https://www.maxivisioneyehospital.com/branches/warangal"
    )

    doctor = Doctor(
        name=Evidence(
            value="Dr. C Sharat Babu",
            source_url=branch_url,
            confidence="high",
        ),
        qualification=Evidence(
            value="MBBS, MS (Ophthalmology)",
            source_url=branch_url,
            confidence="high",
        ),
        hospital_association=Evidence(
            value="Sharat Maxivision, Warangal",
            source_url=branch_url,
            confidence="high",
        ),
        source_urls=[branch_url],
    )

    hospital = Hospital(
        hospital_name=Evidence(
            value="Sharat Maxivision Super Speciality Eye Hospitals",
            source_url=branch_url,
            confidence="high",
        ),
        doctors=[doctor],
    )

    result = db.save_hospital(hospital)

    assert result["status"] == "NEW"
    assert result["roster_verified"] is True

    records = db.get_all_hospitals()
    saved_doctors = records[0]["hospital_data"]["doctors"]

    assert len(saved_doctors) == 1
    assert saved_doctors[0]["name"]["value"] == "Dr. C Sharat Babu"