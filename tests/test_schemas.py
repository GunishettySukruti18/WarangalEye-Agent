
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
    assert doctor.qualification.value == "Not available"


def test_missing_source_rejected():

    try:
        Evidence(
            value="Dr. Example",
            confidence="high"
        )
        assert False, "Expected validation error"

    except ValidationError:
        assert True


def test_unknown_fields_default():

    hospital = Hospital()

    assert hospital.hospital_name.value == "Not available"
    assert hospital.doctors == []
