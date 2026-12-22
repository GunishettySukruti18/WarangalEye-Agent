
from workflow import workflow as wf
from schemas.doctor import Evidence
from schemas.hospital import Hospital


def make_hospital(name):
    return Hospital(
        hospital_name=Evidence(
            value=name,
            source_url="https://example.com",
            confidence="high",
        )
    )


def test_database_node_handles_save_statuses(monkeypatch):
    hospitals = [
        make_hospital("New Eye Hospital"),
        make_hospital("Unchanged Eye Hospital"),
        make_hospital("Updated Eye Hospital"),
    ]

    statuses = iter(["NEW", "NO_CHANGE", "UPDATED"])

    monkeypatch.setattr(
        wf,
        "initialize_database",
        lambda: None,
    )

    monkeypatch.setattr(
        wf,
        "save_hospital",
        lambda hospital: {
            "status": next(statuses),
            "roster_verified": None,
            "hospital_name": hospital.hospital_name.value,
        },
    )

    monkeypatch.setattr(
        wf,
        "get_all_hospitals",
        lambda: [
            {
                "hospital_data": hospital.model_dump(mode="json")
            }
            for hospital in hospitals
        ],
    )

    result = wf.database_node({
        "valid_hospitals": hospitals
    })

    assert result["fresh_hospital_names"] == [
        "new eye hospital",
        "updated eye hospital",
    ]

    assert [
        item["status"] for item in result["save_results"]
    ] == ["NEW", "NO_CHANGE", "UPDATED"]

    assert [
        hospital.hospital_name.value
        for hospital in result["digest_hospitals"]
    ] == [
        hospital.hospital_name.value
        for hospital in hospitals
    ]
    assert len(result["saved_hospitals"]) == 3
