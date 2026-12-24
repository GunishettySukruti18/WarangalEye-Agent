
"""
LangGraph workflow for WarangalEye Agent.
Connects all agents into one automated workflow.
"""

import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import TypedDict
from schemas.hospital import Hospital
from langgraph.graph import StateGraph, END

from agents.researcher import (
    research_eye_hospitals,
    research_doctors_for_hospital,
    research_missing_doctor_fields,
    research_missing_hospital_fields,
)

from agents.extractor import (
    extract_hospitals,
    extract_hospital_data,
    extract_doctors_for_hospital,
    enrich_doctor_details,
)
from agents.validator import validate_hospital
from agents.change_detector import detect_hospital_changes
from agents.writer import generate_email_digest
from agents.sender import send_email

from database import db
from database.db import (
    canonical_hospital_key,
    initialize_database,
    save_hospital,
    get_all_hospitals,
)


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
    digest_hospitals: list
    save_results: list
    saved_hospitals: list
    html_content: str
    email_sent: bool
    email_status: str
    research_status: str
    email_enabled: bool
    allow_partial_email: bool
    use_committed_digest: bool


def email_delivery_enabled(
    event_name: str,
    dry_run: bool,
    authorize_production: bool,
) -> bool:
    """Apply the workflow_dispatch safety policy; schedules are production."""

    if event_name == "schedule":
        return True
    return (
        event_name == "workflow_dispatch"
        and not dry_run
        and authorize_production
    )


# STEP 1: Research Agent

def research_node(state: WarangalEyeState):
    print("\n[Researcher] Searching for eye hospitals...")

    report = research_eye_hospitals()

    successful = report["successful_searches"]
    failed = report["failed_searches"]
    results = report.get("results", [])

    if successful == 0:
        status = "failed"
    elif failed > 0:
        status = "partial"
    elif not results:
        status = "partial"
    else:
        status = "successful"

    print(f"Research status: {status}")
    print(f"Unique results: {len(results)}")

    return {
    "search_results": results,
    "hospital_successful_searches": successful,
    "hospital_failed_searches": failed,
    "research_status": status
}

# STEP 2: Extractor Agent


def extractor_node(state: WarangalEyeState):
    print("\n[Extractor] Extracting hospital information...")

    hospitals = extract_hospitals(state["search_results"])

    hospital_search_results = list(state["search_results"])
    all_doctor_results = []

    doctor_successful_searches = 0
    doctor_failed_searches = 0
    hospital_successful_searches = 0
    hospital_failed_searches = 0
    saved_records = (
        get_all_hospitals()
        if db.DATABASE_PATH.exists()
        else []
    )

    for hospital in hospitals:

        hospital_name = hospital.hospital_name.value
        hospital_key = canonical_hospital_key(hospital_name)
        saved_record = next(
            (
                record
                for record in saved_records
                if canonical_hospital_key(record["hospital_name"])
                == hospital_key
            ),
            None,
        )
        known_hospital = (
            Hospital.model_validate(saved_record["hospital_data"])
            if saved_record
            else None
        )

        hospital_report = research_missing_hospital_fields(
            hospital,
            known_hospital,
        )
        hospital_successful_searches += hospital_report[
            "successful_searches"
        ]
        hospital_failed_searches += hospital_report["failed_searches"]

        for result in hospital_report["results"]:
            supplemental = extract_hospital_data(result)
            if (
                supplemental is None
                or canonical_hospital_key(
                    supplemental.hospital_name.value
                ) != hospital_key
            ):
                continue

            for field_name in (
                "address",
                "contact_number",
                "working_hours",
                "website",
            ):
                current = getattr(hospital, field_name)
                candidate = getattr(supplemental, field_name)
                if (
                    current.value.strip().casefold()
                    in {"", "not available"}
                    and candidate.value.strip().casefold()
                    not in {"", "not available"}
                ):
                    setattr(hospital, field_name, candidate)

            facilities = {
                item.value.strip().casefold(): item
                for item in hospital.facilities
                if item.value.strip()
                and item.value.strip().casefold() != "not available"
            }
            for facility in supplemental.facilities:
                if (
                    facility.value.strip()
                    and facility.value.strip().casefold()
                    != "not available"
                ):
                    facilities[facility.value.strip().casefold()] = facility
            hospital.facilities = list(facilities.values())
            hospital.source_urls = sorted(set(
                hospital.source_urls + supplemental.source_urls
            ))
            hospital_search_results.append(result)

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

        known_doctors = known_hospital.doctors if known_hospital else []
        detail_targets = list(doctors)
        current_doctor_names = {
            doctor.name.value.strip().casefold()
            for doctor in doctors
        }
        detail_targets.extend(
            doctor
            for doctor in known_doctors
            if doctor.name.value.strip().casefold()
            not in current_doctor_names
        )
        detail_report = research_missing_doctor_fields(
            hospital_name,
            detail_targets,
            known_doctors,
        )
        doctor_successful_searches += detail_report[
            "successful_searches"
        ]
        doctor_failed_searches += detail_report["failed_searches"]
        doctor_results.extend(detail_report["results"])
        doctors = enrich_doctor_details(
            detail_targets,
            detail_report["results"],
        )
        all_doctor_results.extend(detail_report["results"])

        # Previously saved doctors are detail-search targets, not evidence
        # that they still belong to today's branch roster.
        hospital.doctors = [
            doctor
            for doctor in doctors
            if doctor.name.value.strip().casefold()
            in current_doctor_names
        ]

        print(
            f"Associated {len(hospital.doctors)} doctors with "
            f"{hospital_name}."
        )

    # Combine hospital and doctor research statistics.
    hospital_successful = (
        state.get("hospital_successful_searches", 0)
        + hospital_successful_searches
    )
    hospital_failed = (
        state.get("hospital_failed_searches", 0)
        + hospital_failed_searches
    )

    total_successful = hospital_successful + doctor_successful_searches
    total_failed = hospital_failed + doctor_failed_searches

    if total_successful == 0:
        research_status = "failed"
    elif total_failed > 0:
        research_status = "partial"
    elif not hospitals:
        research_status = "partial"
    else:
        research_status = "successful"

    print(f"\nOverall research status: {research_status}")

    return {
        "search_results": hospital_search_results,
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

    research_status = state.get("research_status", "failed")
    if not valid_hospitals:
        research_status = "failed"

    return {
        "valid_hospitals": valid_hospitals,
        "validation_errors": validation_errors,
        "research_status": research_status,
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

    # Keep the digest limited to today's validated evidence. save_hospital
    # safely merges older values into these objects for database persistence.
    digest_hospitals = [
        hospital.model_copy(deep=True)
        for hospital in state["valid_hospitals"]
    ]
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
        "digest_hospitals": digest_hospitals,
        "save_results": save_results,
        "saved_hospitals": saved_hospitals
    }


# STEP 6: Writer Agent
def writer_node(state: WarangalEyeState):
    print("\n[Writer] Preparing HTML email digest...")

    use_committed_digest = state.get("use_committed_digest", False)
    if (
        not use_committed_digest
        and os.getenv("GITHUB_EVENT_NAME") == "schedule"
        and state.get("research_status") != "successful"
    ):
        use_committed_digest = True
        print("Fresh research unavailable; using committed digest for scheduled email.")

    if use_committed_digest:
        with open("daily_digest.html", encoding="utf-8") as file:
            html_content = file.read()
        if not html_content.strip():
            raise ValueError("Committed daily_digest.html is empty.")
        print("Using committed HTML digest.")
    else:
        html_content = generate_email_digest(
            state["digest_hospitals"],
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

    return {"html_content": html_content, "use_committed_digest": use_committed_digest}

# STEP 7: Sender Agent
def sender_node(state: WarangalEyeState):
    status = state.get("research_status", "failed")
    use_committed_digest = state.get("use_committed_digest", False)
    has_valid_data = bool(state.get("valid_hospitals")) or use_committed_digest
    explicitly_enabled = state.get("email_enabled", False)
    allow_partial = state.get("allow_partial_email", False)

    allowed_status = (
        status == "successful"
        or (status == "partial" and allow_partial)
        or use_committed_digest
    )

    if not explicitly_enabled:
        print("\n[Sender] Email sending disabled (dry run).")
        return {"email_sent": False, "email_status": "dry_run"}

    if use_committed_digest and status != "successful":
        print(
            "\n[Sender] Sending the explicitly selected committed digest; "
            "fresh research was unavailable."
        )
    elif status == "partial" and allow_partial and has_valid_data:
        print(
            "\n[Sender] Delivering verified partial results under the "
            "explicit partial-delivery policy."
        )

    if not allowed_status or not has_valid_data:
        print(
            "\n[Sender] Email withheld: research status or validated "
            "hospital data does not meet delivery policy."
        )
        return {"email_sent": False, "email_status": "withheld"}

    if os.getenv("GITHUB_EVENT_NAME") == "schedule":
        timezone = ZoneInfo("Asia/Kolkata")
        now = datetime.now(timezone)
        target = now.replace(hour=10, minute=0, second=0, microsecond=0)
        delay = (target - now).total_seconds()
        if delay > 0:
            print(f"[Sender] Waiting until 10:00 AM IST ({delay:.0f}s).")
            time.sleep(delay)

    print("\n[Sender] Sending daily email digest...")
    result = send_email(state["html_content"])
    return {
        "email_sent": result,
        "email_status": "sent" if result else "failed",
    }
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

def run_warangaleye(
    email_enabled: bool | None = None,
    allow_partial_email: bool | None = None,
):

    print("\n======================================")
    print("     WARANGALEYE AGENT STARTED")
    print("======================================")

    # Initialize database before starting the workflow
    initialize_database()

    app = build_workflow()

    if email_enabled is None:
        event_name = os.getenv("GITHUB_EVENT_NAME", "workflow_dispatch")
        dry_run = os.getenv(
            "WARANGALEYE_DRY_RUN", "true"
        ).strip().lower() == "true"
        authorize_production = os.getenv(
            "WARANGALEYE_AUTHORIZE_PRODUCTION", "false"
        ).strip().lower() == "true"
        email_enabled = email_delivery_enabled(
            event_name,
            dry_run,
            authorize_production,
        )
    if allow_partial_email is None:
        allow_partial_email = os.getenv(
            "WARANGALEYE_ALLOW_PARTIAL_EMAIL", "false"
        ).strip().lower() == "true"
    use_committed_digest = (
        os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and os.getenv(
            "WARANGALEYE_USE_COMMITTED_DIGEST", "false"
        ).strip().lower() == "true"
    )

    result = app.invoke({
        "email_enabled": email_enabled,
        "allow_partial_email": allow_partial_email,
        "use_committed_digest": use_committed_digest,
    })

    print("\n======================================")
    print("     WORKFLOW EXECUTION COMPLETED")
    print("======================================")

    email_sent = result.get("email_sent", False)
    email_status = result.get("email_status", "unknown")
    print(f"Email sent: {email_sent}")
    if email_enabled and not email_sent:
        raise RuntimeError(
            f"Authorized email delivery did not complete (status: {email_status})."
        )


if __name__ == "__main__":
    run_warangaleye()
