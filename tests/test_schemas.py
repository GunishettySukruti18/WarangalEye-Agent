
from pydantic import ValidationError

from schemas.doctor import Doctor, Evidence
from schemas.hospital import Hospital


def test_hospital_creation():

    hospital = Hospital(
        hospital_name=Evidence(
            value="Example Eye Hospital",
            source_url="https://example.com",
            confidence="high"
        )
    )

    assert hospital.hospital_name.value == "Example Eye Hospital"
    assert hospital.address.value == "Not available"


def test_doctor_creation():

    doctor = Doctor(
        name=Evidence(
            value="Dr. Example",
            source_url="https://example.com/doctors",
            confidence="high"
        )
    )

    assert doctor.name.value == "Dr. Example"
    assert doctor.specialization.value == "Not available"


def test_missing_source_rejected():

    try:
        Evidence(
            value="Dr. Example",
            confidence="high"
        )
        assert False, "Expected validation error"

    except ValidationError:
        assert True


def test_provenance_note_can_document_unverified_user_provided_value():
    evidence = Evidence(
        value="6 years",
        source_note="User-provided; unverified",
        confidence="low",
    )

    assert evidence.value == "6 years"
    assert evidence.source_url is None


def test_unknown_fields_default():

    hospital = Hospital()

    assert hospital.hospital_name.value == "Not available"
    assert hospital.doctors == []


def test_removed_fields_are_absent_and_legacy_json_is_readable():
    legacy_record = {
        "hospital_name": {
            "value": "Example Eye Hospital",
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        },
        "address": {
            "value": "Warangal",
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        },
        "website": {
            "value": "https://example.com",
            "source_url": "https://example.com/hospital",
            "confidence": "high",
        },
        "google_maps_link": {"value": "https://maps.example", "source_url": None},
        "appointment_booking_link": {"value": "https://book.example", "source_url": None},
        "rating": {"value": "5", "source_url": "https://example.com"},
        "rating_reviews": {"value": "Reviews", "source_url": "https://example.com"},
        "emergency_services": {"value": "24 hours", "source_url": "https://example.com"},
        "doctors": [
            {
                "name": {
                    "value": "Dr. Example",
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
                "qualification": {
                    "value": "MBBS",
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
                "consultation_timings": {
                    "value": "Weekdays",
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
                "consultation_fee": {
                    "value": "500",
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
                "booking_link": {
                    "value": "https://book.example",
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
                "hospital_association": {
                    "value": "Example Eye Hospital",
                    "source_url": "https://example.com/doctor",
                    "confidence": "high",
                },
            }
        ],
    }

    hospital = Hospital.model_validate(legacy_record)
    serialized = hospital.model_dump(mode="json")

    assert hospital.hospital_name.value == "Example Eye Hospital"
    assert hospital.address.value == "Warangal"
    assert hospital.website.value == "https://example.com"
    assert hospital.doctors[0].specialization.value == "Ophthalmology"
    assert hospital.doctors[0].experience.value == "10 years"
    assert hospital.doctors[0].hospital_association.value == "Example Eye Hospital"
    assert hospital.doctors[0].consultation_timings.value == "Weekdays"

    assert not {
        "google_maps_link",
        "appointment_booking_link",
        "rating",
        "rating_reviews",
        "emergency_services",
    }.intersection(serialized)
    assert not {
        "qualification",
        "consultation_fee",
        "booking_link",
    }.intersection(serialized["doctors"][0])


def test_removed_fields_are_not_schema_attributes():
    assert not {
        "google_maps_link",
        "appointment_booking_link",
        "rating",
        "rating_reviews",
        "emergency_services",
    }.intersection(Hospital.model_fields)
    assert not {
        "qualification",
        "consultation_fee",
        "booking_link",
    }.intersection(Doctor.model_fields)
