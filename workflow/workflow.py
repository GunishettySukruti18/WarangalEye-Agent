
"""
LangGraph workflow for WarangalEye Agent.
Connects all agents into one automated workflow.
"""

from typing import TypedDict

from langgraph.graph import StateGraph, END

from agents.researcher import research_eye_hospitals
from agents.extractor import extract_hospitals
from agents.validator import validate_hospital
from agents.change_detector import detect_hospital_changes
from agents.writer import generate_email_digest
from agents.sender import send_email

from database.db import initialize_database, save_hospital


# Shared state passed between workflow agents
class WarangalEyeState(TypedDict, total=False):
    search_results: list
    hospitals: list
    valid_hospitals: list
    validation_errors: list
    changes: list
    html_content: str
    email_sent: bool


# STEP 1: Research Agent
def research_node(state: WarangalEyeState):
    print("\n[Researcher] Searching for eye hospitals...")

    results = research_eye_hospitals()

    return {"search_results": results}


# STEP 2: Extractor Agent
def extractor_node(state: WarangalEyeState):
    print("\n[Extractor] Extracting hospital information...")

    hospitals = extract_hospitals(state["search_results"])

    return {"hospitals": hospitals}


# STEP 3: Validator Agent
def validator_node(state: WarangalEyeState):
    print("\n[Validator] Validating hospital information...")

    allowed_urls = [
        result["url"]
        for result in state["search_results"]
        if result.get("url")
    ]

    valid_hospitals = []
    validation_errors = []

    for hospital in state["hospitals"]:
        result = validate_hospital(hospital, allowed_urls)

        if result["valid"]:
            valid_hospitals.append(hospital)
        else:
            validation_errors.extend(result["errors"])
            print(
                f"Rejected: {hospital.hospital_name.value}"
            )

    print(f"Valid hospitals: {len(valid_hospitals)}")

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

    for hospital in state["valid_hospitals"]:
        save_hospital(hospital)

    print("Database update completed.")

    return {}


# STEP 6: Writer Agent
def writer_node(state: WarangalEyeState):
    print("\n[Writer] Generating HTML email digest...")

    html_content = generate_email_digest(
        state["valid_hospitals"],
        state["changes"]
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
