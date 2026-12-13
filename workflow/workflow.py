
"""
LangGraph workflow for WarangalEye Agent.
Connects all agents into one automated workflow.
"""

from typing import TypedDict
from schemas.hospital import Hospital
from langgraph.graph import StateGraph, END

from agents.researcher import (
    research_eye_hospitals,
    research_doctors_for_hospital
)

from agents.extractor import (
    extract_hospitals,
    extract_doctors_for_hospital
)
from agents.validator import validate_hospital
from agents.change_detector import detect_hospital_changes
from agents.writer import generate_email_digest
from agents.sender import send_email

from database.db import initialize_database, save_hospital, get_all_hospitals


# Shared state passed between workflow agents
class WarangalEyeState(TypedDict, total=False):
    search_results: list
    hospital_successful_searches: int
    hospital_failed_searches: int
    doctor_search_results: list
    hospitals: list
    valid_hospitals: list
    validation_errors: list
    changes: list
    fresh_hospital_names: list
    save_results: list
    saved_hospitals: list
    html_content: str
    email_sent: bool
    research_status: str


# STEP 1: Research Agent

def research_node(state: WarangalEyeState):
    print("\n[Researcher] Searching for eye hospitals...")

    report = research_eye_hospitals()

    successful = report["successful_searches"]
    failed = report["failed_searches"]

    if successful == 0:
        status = "failed"
    elif failed > 0:
        status = "partial"
    else:
        status = "successful"

    print(f"Research status: {status}")
    print(f"Unique results: {len(report['results'])}")

    return {
    "search_results": report["results"],
    "hospital_successful_searches": successful,
    "hospital_failed_searches": failed,
    "research_status": status
}

# STEP 2: Extractor Agent


def extractor_node(state: WarangalEyeState):
    print("\n[Extractor] Extracting hospital information...")

    hospitals = extract_hospitals(state["search_results"])

    all_doctor_results = []

    doctor_successful_searches = 0
    doctor_failed_searches = 0

    for hospital in hospitals:

        hospital_name = hospital.hospital_name.value

        print(f"\n[Doctor Research] Researching {hospital_name}...")

        doctor_report = research_doctors_for_hospital(
            hospital_name,
            return_report=True
        )

        doctor_results = doctor_report["results"]

        doctor_successful_searches += doctor_report["successful_searches"]
        doctor_failed_searches += doctor_report["failed_searches"]

        all_doctor_results.extend(doctor_results)

        doctors = extract_doctors_for_hospital(
            hospital_name,
            doctor_results
        )

        hospital.doctors = doctors

        print(
            f"Associated {len(doctors)} doctors with "
            f"{hospital_name}."
        )

    # Combine hospital and doctor research statistics.
    hospital_successful = state.get("hospital_successful_searches", 0)
    hospital_failed = state.get("hospital_failed_searches", 0)

    total_successful = hospital_successful + doctor_successful_searches
    total_failed = hospital_failed + doctor_failed_searches

    if total_successful == 0:
        research_status = "failed"
    elif total_failed > 0:
        research_status = "partial"
    else:
        research_status = "successful"

    print(f"\nOverall research status: {research_status}")

    return {
        "hospitals": hospitals,
        "doctor_search_results": all_doctor_results,
        "research_status": research_status
    }


# STEP 3: Validator Agent

def validator_node(state: WarangalEyeState):
    print("\n[Validator] Validating hospital information...")

    # Sources collected during hospital research
    hospital_urls = [
        result["url"]
        for result in state["search_results"]
        if result.get("url")
    ]

    # Sources collected during doctor research
    doctor_urls = [
        result["url"]
        for result in state.get("doctor_search_results", [])
        if result.get("url")
    ]

    valid_hospitals = []
    validation_errors = []

    for hospital in state["hospitals"]:
        result = validate_hospital(
            hospital,
            hospital_urls,
            doctor_urls
        )

        if result["valid"]:
            valid_hospitals.append(hospital)
            print(f"Validated: {hospital.hospital_name.value}")
        else:
            validation_errors.extend(result["errors"])
            print(f"Rejected: {hospital.hospital_name.value}")

            for error in result["errors"]:
                print(f"  - {error}")

    print(f"\nValid hospitals: {len(valid_hospitals)}")
    print(f"Validation errors: {len(validation_errors)}")

    return {
        "valid_hospitals": valid_hospitals,
        "validation_errors": validation_errors
    }


# STEP 4: Change Detection Agent
def change_detector_node(state: WarangalEyeState):
    print("\n[Change Detector] Checking for updates...")

    changes = []

    for hospital in state["valid_hospitals"]:
        result = detect_hospital_changes(hospital)
        changes.append(result)

        print(
            f"{result['hospital_name']}: {result['status']}"
        )

    return {"changes": changes}



# STEP 5: Database Agent

def database_node(state: WarangalEyeState):
    print("\n[Database] Saving hospital records...")

    initialize_database()

    fresh_hospital_names = []
    save_results = []

    for hospital in state["valid_hospitals"]:

        result = save_hospital(hospital)
        save_results.append(result)

        hospital_name = hospital.hospital_name.value.strip().lower()
        status = result["status"]

        print(f"{hospital_name}: {status}")

        # Only genuinely new or updated hospitals are fresh.
        if status in ("NEW", "UPDATED"):
            fresh_hospital_names.append(hospital_name)

        if result["roster_verified"] is True:
            print(f"  Official doctor roster verified: {hospital_name}")

        elif result["roster_verified"] is False:
            print(f"  WARNING: Official doctor roster not verified: {hospital_name}")

    # Retrieve all saved hospital records.
    records = get_all_hospitals()

    saved_hospitals = [
        Hospital.model_validate(record["hospital_data"])
        for record in records
    ]

    print(f"\nNew or updated hospitals: {len(fresh_hospital_names)}")
    print(f"Total saved hospitals: {len(saved_hospitals)}")

    return {
        "fresh_hospital_names": fresh_hospital_names,
        "save_results": save_results,
        "saved_hospitals": saved_hospitals
    }


# STEP 6: Writer Agent
def writer_node(state: WarangalEyeState):
    print("\n[Writer] Generating HTML email digest...")

    html_content = generate_email_digest(
        state["saved_hospitals"],
        state["changes"],
        fresh_hospital_names=state["fresh_hospital_names"],
        research_status=state.get("research_status", "failed")
    )

    with open(
        "daily_digest.html",
        "w",
        encoding="utf-8"
    ) as file:
        file.write(html_content)

    print("HTML digest generated successfully.")

    return {"html_content": html_content}

# STEP 7: Sender Agent
def sender_node(state: WarangalEyeState):
    print("\n[Sender] Sending daily email digest...")

    result = send_email(state["html_content"])

    return {"email_sent": result}


# Build the LangGraph workflow
def build_workflow():

    graph = StateGraph(WarangalEyeState)

    graph.add_node("researcher", research_node)
    graph.add_node("extractor", extractor_node)
    graph.add_node("validator", validator_node)
    graph.add_node("change_detector", change_detector_node)
    graph.add_node("database", database_node)
    graph.add_node("writer", writer_node)
    graph.add_node("sender", sender_node)

    graph.set_entry_point("researcher")

    graph.add_edge("researcher", "extractor")
    graph.add_edge("extractor", "validator")
    graph.add_edge("validator", "change_detector")
    graph.add_edge("change_detector", "database")
    graph.add_edge("database", "writer")
    graph.add_edge("writer", "sender")
    graph.add_edge("sender", END)

    return graph.compile()


# Run the complete workflow

def run_warangaleye():

    print("\n======================================")
    print("     WARANGALEYE AGENT STARTED")
    print("======================================")

    # Initialize database before starting the workflow
    initialize_database()

    app = build_workflow()

    result = app.invoke({})

    print("\n======================================")
    print("     WORKFLOW EXECUTION COMPLETED")
    print("======================================")

    print(f"Email sent: {result.get('email_sent', False)}")


if __name__ == "__main__":
    run_warangaleye()
