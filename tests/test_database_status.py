import json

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


def test_saving_legacy_record_merges_retained_data_safely(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "test.db")
    db.initialize_database()

    doctor = Doctor(
        name=Evidence(
            value="Dr. Example",
            source_url="https://example.com/doctor",
            confidence="high",
        ),
        specialization=Evidence(
            value="Ophthalmology",
            source_url="https://example.com/doctor",
            confidence="high",
        ),
        experience=Evidence(
            value="10 years",
            source_url="https://example.com/doctor",
            confidence="high",
        ),
        consultation_timings=Evidence(
            value="Weekdays",
            source_url="https://example.com/doctor",
            confidence="high",
        ),
        hospital_association=Evidence(
            value="Example Eye Hospital",
            source_url="https://example.com/doctor",
            confidence="high",
        ),
        source_urls=["https://example.com/doctor"],
    )
    existing = Hospital(
        hospital_name=Evidence(
            value="Example Eye Hospital",
            source_url="https://example.com/hospital",
            confidence="high",
        ),
        address=Evidence(
            value="Warangal",
            source_url="https://example.com/hospital",
            confidence="high",
        ),
        contact_number=Evidence(
            value="9876543210",
            source_url="https://example.com/hospital",
            confidence="high",
        ),
        working_hours=Evidence(
            value="Weekdays",
            source_url="https://example.com/hospital",
            confidence="high",
        ),
        website=Evidence(
            value="https://example.com",
            source_url="https://example.com/hospital",
            confidence="high",
        ),
        facilities=[
            Evidence(
                value="Diagnostic services",
                source_url="https://example.com/hospital",
                confidence="high",
            )
        ],
        doctors=[doctor],
    )
    db.save_hospital(existing)

    connection = db.get_connection()
    try:
        row = connection.execute(
            "SELECT id, hospital_data FROM hospitals"
        ).fetchone()
        legacy_data = json.loads(row["hospital_data"])
        legacy_data.update({
            "google_maps_link": {
                "value": "Not available",
                "source_url": None,
                "confidence": "low",
            },
            "appointment_booking_link": {
                "value": "Not available",
                "source_url": None,
                "confidence": "low",
            },
            "rating": {
                "value": "Not available",
                "source_url": None,
                "confidence": "low",
            },
            "rating_reviews": {
                "value": "Not available",
                "source_url": None,
                "confidence": "low",
            },
            "emergency_services": {
                "value": "Not available",
                "source_url": None,
                "confidence": "low",
            },
        })
        legacy_data["doctors"][0].update({
            "qualification": {
                "value": "MBBS",
                "source_url": "https://example.com/doctor",
                "confidence": "high",
            },
            "consultation_fee": {
                "value": "500",
                "source_url": "https://example.com/doctor",
                "confidence": "high",
            },
            "booking_link": {
                "value": "https://example.com/book",
                "source_url": "https://example.com/doctor",
                "confidence": "high",
            },
        })
        connection.execute(
            "UPDATE hospitals SET hospital_data = ?, content_hash = ? "
            "WHERE id = ?",
            (
                json.dumps(legacy_data),
                db.calculate_content_hash(legacy_data),
                row["id"],
            ),
        )
        connection.commit()
    finally:
        connection.close()

    updated = make_hospital(address="Hanamkonda, Warangal")
    result = db.save_hospital(updated)

    records = db.get_all_hospitals()

    assert result["status"] == "UPDATED"
    assert len(records) == 1
    saved_data = records[0]["hospital_data"]
    assert saved_data["address"]["value"] == "Hanamkonda, Warangal"
    assert saved_data["contact_number"]["value"] == "9876543210"
    assert saved_data["working_hours"]["value"] == "Weekdays"
    assert saved_data["website"]["value"] == "https://example.com"
    assert saved_data["facilities"][0]["value"] == "Diagnostic services"
    assert saved_data["doctors"][0]["specialization"]["value"] == "Ophthalmology"
    assert saved_data["doctors"][0]["experience"]["value"] == "10 years"
    assert saved_data["doctors"][0]["consultation_timings"]["value"] == "Weekdays"
    assert "qualification" not in saved_data["doctors"][0]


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


def test_verified_roster_does_not_replace_populated_doctor_fields(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "test.db")
    db.initialize_database()
    branch_url = (
        "https://www.centreforsight.net/"
        "eye-hospitals-india/warangal"
    )
    hospital_name = (
        "Centre For Sight at Kakathiya Eye Hospital, Warangal"
    )

    def make_doctor(specialization):
        return Doctor(
            name=Evidence(
                value="Dr. Praveen P",
                source_url=branch_url,
                confidence="high",
            ),
            specialization=specialization,
            hospital_association=Evidence(
                value=hospital_name,
                source_url=branch_url,
                confidence="high",
            ),
            source_urls=[branch_url],
        )

    def make_hospital(doctor):
        return Hospital(
            hospital_name=Evidence(
                value=hospital_name,
                source_url=branch_url,
                confidence="high",
            ),
            doctors=[doctor],
        )

    db.save_hospital(make_hospital(make_doctor(Evidence(
        value="Cataract and refractive",
        source_url=branch_url,
        confidence="high",
    ))))
    result = db.save_hospital(make_hospital(make_doctor(Evidence())))

    saved = db.get_all_hospitals()[0]["hospital_data"]["doctors"][0]
    assert result["roster_verified"] is True
    assert saved["specialization"]["value"] == "Cataract and refractive"


def test_official_doctor_profile_requires_branch_roster_evidence():
    branch_url = (
        "https://centreforsight.net/eye-hospitals-india/warangal"
    )
    profile_url = "https://centreforsight.net/doctor/dr-praveen-p"
    doctor = Doctor(
        name=Evidence(
            value="Dr. Praveen P",
            source_url=branch_url,
            confidence="high",
        ),
        specialization=Evidence(
            value="Cataract",
            source_url=profile_url,
            confidence="high",
        ),
        hospital_association=Evidence(
            value=(
                "Centre For Sight at Kakathiya Eye Hospital, Warangal"
            ),
            source_url=branch_url,
            confidence="high",
        ),
        source_urls=[branch_url, profile_url],
    )
    hospital = Hospital(
        hospital_name=Evidence(
            value=(
                "Centre For Sight at Kakathiya Eye Hospital, Warangal"
            ),
            source_url=branch_url,
            confidence="high",
        ),
        doctors=[doctor],
    )

    assert db.get_verified_branch_doctors(hospital) == [doctor]

    doctor.source_urls.append("https://example.com/unrelated")
    assert db.get_verified_branch_doctors(hospital) is None


def test_centre_for_sight_name_variations_share_identity():
    assert (
        db.canonical_hospital_key("Centre For Sight")
        == db.canonical_hospital_key("Centre For Sight, Warangal")
    )
    assert (
        db.canonical_hospital_key(
            "Centre For Sight at Kakathiya Eye Hospital, Warangal"
        )
        == db.canonical_hospital_key("Centre For Sight, Warangal")
    )


def test_doctor_merge_deduplicates_names_with_punctuation_variants():
    source = "https://example.com/doctor"
    existing = Doctor(
        name=Evidence(value="Dr. Example", source_url=source),
        specialization=Evidence(
            value="Retina specialist",
            source_url=source,
        ),
    )
    incoming = Doctor(
        name=Evidence(value="Dr Example", source_url=source),
    )

    merged = db.merge_general_doctors([existing], [incoming])

    assert len(merged) == 1
    assert merged[0].specialization.value == "Retina specialist"


def test_agarwals_name_variations_share_identity():
    assert (
        db.canonical_hospital_key("Dr Agarwals Eye Hospital")
        == db.canonical_hospital_key("Dr Agarwals Eye Hospital, Warangal")
    )

def test_different_centre_for_sight_names_do_not_create_duplicates(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(db, "DATABASE_PATH", tmp_path / "test.db")
    db.initialize_database()

    first = Hospital(
        hospital_name=Evidence(
            value="Centre For Sight",
            source_url="https://www.centreforsight.net/eye-hospitals-india/warangal",
            confidence="high",
        )
    )

    second = Hospital(
        hospital_name=Evidence(
            value="Centre For Sight, Warangal",
            source_url="https://www.centreforsight.net/eye-hospitals-india/warangal",
            confidence="high",
        )
    )

    db.save_hospital(first)
    result = db.save_hospital(second)

    records = db.get_all_hospitals()

    assert result["status"] != "NEW"
    assert len(records) == 1