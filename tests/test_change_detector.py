from agents import change_detector
from schemas.doctor import Evidence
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