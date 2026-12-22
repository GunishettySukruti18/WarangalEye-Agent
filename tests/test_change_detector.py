from agents import change_detector
from schemas.doctor import Doctor, Evidence
from schemas.hospital import Hospital


def test_empty_doctor_extraction_does_not_report_doctors_removed(
    monkeypatch,
):
    hospital = Hospital(
        hospital_name=Evidence(
    value="Example Eye Hospital",
    source_url="https://example.com",
    confidence="high",
),
    )

    previous_data = hospital.model_dump(mode="json")

    previous_data["doctors"] = [
        {
            "name": {
                "value": "Dr Existing Doctor",
                "source_url": "https://example.com",
                "confidence": "high",
            }
        }
    ]

    monkeypatch.setattr(
        change_detector,
        "get_all_hospitals",
        lambda: [
            {
                "hospital_name": "Example Eye Hospital",
                "hospital_data": previous_data,
            }
        ],
    )

    result = change_detector.detect_hospital_changes(hospital)

    assert result["status"] == "NO CHANGE"
    assert "Doctors updated." not in result["changes"]


def test_hospital_alias_variations_match_canonically(monkeypatch):
    hospital = Hospital(
        hospital_name=Evidence(
            value="Centre For Sight, Warangal",
            source_url="https://www.centreforsight.net",
            confidence="high",
        )
    )

    monkeypatch.setattr(
        change_detector,
        "get_all_hospitals",
        lambda: [{
            "hospital_name": "Centre For Sight",
            "hospital_data": hospital.model_dump(mode="json"),
        }],
    )

    result = change_detector.detect_hospital_changes(hospital)

    assert result["status"] == "NO CHANGE"


def test_legacy_removed_fields_do_not_create_change_detection(monkeypatch):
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
        hospital_association=Evidence(
            value="Example Eye Hospital",
            source_url="https://example.com/doctor",
            confidence="high",
        ),
        source_urls=["https://example.com/doctor"],
    )
    hospital = Hospital(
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
        doctors=[doctor],
    )
    previous_data = hospital.model_dump(mode="json")
    previous_data["google_maps_link"] = {
        "value": "Not available",
        "source_url": None,
        "confidence": "low",
    }
    previous_data["rating"] = {
        "value": "Not available",
        "source_url": None,
        "confidence": "low",
    }
    previous_data["doctors"][0]["qualification"] = {
        "value": "MBBS",
        "source_url": "https://example.com/doctor",
        "confidence": "high",
    }

    monkeypatch.setattr(
        change_detector,
        "get_all_hospitals",
        lambda: [{
            "hospital_name": "Example Eye Hospital",
            "hospital_data": previous_data,
        }],
    )

    result = change_detector.detect_hospital_changes(hospital)

    assert result["status"] == "NO CHANGE"
    assert result["changes"] == []


def test_unavailable_fields_do_not_replace_or_report_verified_values(
    monkeypatch,
):
    previous = Hospital(
        hospital_name=Evidence(
            value="Example Eye Hospital",
            source_url="https://example.com/hospital",
        ),
        address=Evidence(
            value="1 Main Road, Warangal",
            source_url="https://example.com/hospital",
        ),
        doctors=[
            Doctor(
                name=Evidence(
                    value="Dr Example",
                    source_url="https://example.com/doctor",
                ),
                specialization=Evidence(
                    value="Retina specialist",
                    source_url="https://example.com/doctor",
                ),
                hospital_association=Evidence(
                    value="Example Eye Hospital",
                    source_url="https://example.com/doctor",
                ),
            )
        ],
    )
    current = Hospital(
        hospital_name=previous.hospital_name,
        address=Evidence(),
        doctors=[
            Doctor(
                name=previous.doctors[0].name,
                specialization=Evidence(),
                hospital_association=previous.doctors[0].hospital_association,
            )
        ],
    )

    monkeypatch.setattr(
        change_detector,
        "get_all_hospitals",
        lambda: [{
            "hospital_name": "Example Eye Hospital",
            "hospital_data": previous.model_dump(mode="json"),
        }],
    )

    result = change_detector.detect_hospital_changes(current)

    assert result["status"] == "NO CHANGE"
    assert result["changes"] == []