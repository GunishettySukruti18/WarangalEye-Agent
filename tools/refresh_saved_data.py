"""Research missing saved hospital data without running the daily workflow."""

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from agents.extractor import (
    enrich_doctor_details,
    extract_doctors_for_hospital,
    extract_hospital_data,
)
from agents.researcher import (
    research_doctors_for_hospital,
    research_missing_doctor_fields,
    research_missing_hospital_fields,
)
from agents.validator import validate_hospital
from config.settings import DATABASE_PATH
from database import db
from schemas.doctor import Evidence
from schemas.hospital import Hospital


PLAN_VERSION = 3
HOSPITAL_FIELDS = (
    "address",
    "contact_number",
    "working_hours",
    "website",
)


def _is_missing(value: str | None) -> bool:
    return (
        not value
        or not value.strip()
        or value.strip().casefold() == "not available"
    )


def _doctor_key(name: str) -> str:
    return "".join(
        character
        for character in name.casefold()
        if character.isalnum()
    )


def _record_fingerprint(rows) -> str:
    stable_rows = [
        [
            row["id"],
            row["hospital_name"],
            row["hospital_data"],
            row["content_hash"],
            row["updated_at"],
        ]
        for row in rows
    ]
    serialized = json.dumps(
        stable_rows,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def _read_snapshot(database_path: Path):
    database_path = Path(database_path).resolve(strict=True)
    connection = sqlite3.connect(
        database_path.as_uri() + "?mode=ro",
        uri=True,
    )
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            """
            SELECT id, hospital_name, hospital_data, content_hash, updated_at
            FROM hospitals
            ORDER BY id
            """
        ).fetchall()
    finally:
        connection.close()

    return database_path, rows, _record_fingerprint(rows)


def _evidence_urls(hospital: Hospital) -> tuple[set[str], set[str]]:
    hospital_urls = set(hospital.source_urls)
    doctor_urls = set()

    for field_name in (
        "hospital_name",
        "address",
        "contact_number",
        "working_hours",
        "website",
    ):
        source_url = getattr(hospital, field_name).source_url
        if source_url:
            hospital_urls.add(source_url)

    for facility in hospital.facilities:
        if facility.source_url:
            hospital_urls.add(facility.source_url)

    for doctor in hospital.doctors:
        doctor_urls.update(doctor.source_urls)
        for field_name in (
            "name",
            "specialization",
            "experience",
            "consultation_timings",
            "hospital_association",
        ):
            source_url = getattr(doctor, field_name).source_url
            if source_url:
                doctor_urls.add(source_url)

    return hospital_urls, doctor_urls


def _merge_hospital_search_results(
    hospital: Hospital,
    results: list[dict],
) -> None:
    hospital_key = db.canonical_hospital_key(
        hospital.hospital_name.value
    )
    for result in results:
        supplemental = extract_hospital_data(result)
        if (
            supplemental is None
            or db.canonical_hospital_key(
                supplemental.hospital_name.value
            ) != hospital_key
        ):
            continue

        accepted_information = False
        for field_name in HOSPITAL_FIELDS:
            current = getattr(hospital, field_name)
            candidate = getattr(supplemental, field_name)
            if _is_missing(current.value) and not _is_missing(candidate.value):
                setattr(hospital, field_name, candidate)
                accepted_information = True

        current_facilities = {
            item.value.strip().casefold(): item
            for item in hospital.facilities
            if not _is_missing(item.value)
        }
        for facility in supplemental.facilities:
            if not _is_missing(facility.value):
                current_facilities.setdefault(
                    facility.value.strip().casefold(),
                    facility,
                )
                accepted_information = True
        hospital.facilities = list(current_facilities.values())

        if accepted_information and result.get("url"):
            hospital.source_urls = sorted(
                set(hospital.source_urls) | {result["url"]}
            )


def _change_summary(before: Hospital, after: Hospital) -> list[str]:
    changes = []
    for field_name in HOSPITAL_FIELDS:
        old_value = getattr(before, field_name).value
        new_value = getattr(after, field_name).value
        if old_value != new_value:
            changes.append(
                f"{field_name}: {old_value} -> {new_value}"
            )

    old_facilities = {
        item.value.strip().casefold(): item.value
        for item in before.facilities
        if not _is_missing(item.value)
    }
    for item in after.facilities:
        key = item.value.strip().casefold()
        if not _is_missing(item.value) and key not in old_facilities:
            changes.append(f"facility added: {item.value}")

    old_doctors = {
        _doctor_key(doctor.name.value): doctor
        for doctor in before.doctors
        if _doctor_key(doctor.name.value)
    }
    for doctor in after.doctors:
        key = _doctor_key(doctor.name.value)
        if not key:
            continue
        previous = old_doctors.get(key)
        if previous is None:
            changes.append(f"doctor added: {doctor.name.value}")
            continue
        for field_name in (
            "specialization",
            "experience",
            "consultation_timings",
            "hospital_association",
        ):
            old_value = getattr(previous, field_name).value
            new_value = getattr(doctor, field_name).value
            if old_value != new_value:
                changes.append(
                    f"{doctor.name.value} {field_name}: "
                    f"{old_value} -> {new_value}"
                )
    return changes


def _doctor_findings(before: Hospital, after: Hospital) -> list[dict]:
    previous_doctors = {
        _doctor_key(doctor.name.value): doctor
        for doctor in before.doctors
        if _doctor_key(doctor.name.value)
    }
    findings = []
    for doctor in after.doctors:
        key = _doctor_key(doctor.name.value)
        previous = previous_doctors.get(key)
        for field_name in (
            "specialization",
            "experience",
            "consultation_timings",
            "hospital_association",
        ):
            field = getattr(doctor, field_name)
            old_value = (
                getattr(previous, field_name).value
                if previous is not None
                else "Not available"
            )
            if not _is_missing(field.value) and field.value != old_value:
                findings.append({
                    "doctor": doctor.name.value,
                    "field": field_name,
                    "value": field.value,
                    "source_url": field.source_url,
                })
    return findings


def _changed_source_urls(before: Hospital, after: Hospital) -> list[str]:
    sources = set()
    for field_name in HOSPITAL_FIELDS:
        old_field = getattr(before, field_name)
        new_field = getattr(after, field_name)
        if old_field.value != new_field.value and new_field.source_url:
            sources.add(new_field.source_url)

    old_facilities = {
        item.value.strip().casefold()
        for item in before.facilities
        if not _is_missing(item.value)
    }
    for facility in after.facilities:
        if (
            not _is_missing(facility.value)
            and facility.value.strip().casefold() not in old_facilities
            and facility.source_url
        ):
            sources.add(facility.source_url)

    old_doctors = {
        _doctor_key(doctor.name.value): doctor
        for doctor in before.doctors
        if _doctor_key(doctor.name.value)
    }
    for doctor in after.doctors:
        previous = old_doctors.get(_doctor_key(doctor.name.value))
        if previous is None:
            sources.update(
                source
                for source in doctor.source_urls
                if source
            )
        else:
            for field_name in (
                "name",
                "specialization",
                "experience",
                "consultation_timings",
                "hospital_association",
            ):
                old_field = getattr(previous, field_name)
                new_field = getattr(doctor, field_name)
                if old_field.value != new_field.value and new_field.source_url:
                    sources.add(new_field.source_url)
    return sorted(sources)


def _ensure_existing_information_preserved(
    original: Hospital,
    candidate: Hospital,
) -> None:
    for field_name in HOSPITAL_FIELDS:
        old_value = getattr(original, field_name).value
        new_value = getattr(candidate, field_name).value
        if not _is_missing(old_value) and _is_missing(new_value):
            raise ValueError(
                f"Proposal removes existing hospital {field_name}."
            )

    candidate_facilities = {
        item.value.strip().casefold()
        for item in candidate.facilities
        if not _is_missing(item.value)
    }
    for facility in original.facilities:
        if (
            not _is_missing(facility.value)
            and facility.value.strip().casefold() not in candidate_facilities
        ):
            raise ValueError(
                f"Proposal removes existing facility: {facility.value}"
            )

    candidate_doctors = {
        _doctor_key(doctor.name.value): doctor
        for doctor in candidate.doctors
        if _doctor_key(doctor.name.value)
    }
    for old_doctor in original.doctors:
        key = _doctor_key(old_doctor.name.value)
        if not key:
            continue
        new_doctor = candidate_doctors.get(key)
        if new_doctor is None:
            raise ValueError(
                f"Proposal removes existing doctor: {old_doctor.name.value}"
            )
        for field_name in (
            "name",
            "specialization",
            "experience",
            "consultation_timings",
            "hospital_association",
        ):
            old_value = getattr(old_doctor, field_name).value
            new_value = getattr(new_doctor, field_name).value
            if not _is_missing(old_value) and _is_missing(new_value):
                raise ValueError(
                    f"Proposal removes existing {field_name} for "
                    f"{old_doctor.name.value}."
                )


def _sanitize_roster_sources(
    original: Hospital,
    candidate: Hospital,
) -> list[dict]:
    rule = db.ROSTER_RULES.get(
        candidate.hospital_name.value.strip().casefold()
    )
    if rule is None:
        return []

    original_doctors = {
        _doctor_key(doctor.name.value): doctor
        for doctor in original.doctors
        if _doctor_key(doctor.name.value)
    }
    findings = []
    for doctor in candidate.doctors:
        previous = original_doctors.get(_doctor_key(doctor.name.value))
        for field_name in (
            "name",
            "specialization",
            "experience",
            "consultation_timings",
            "hospital_association",
        ):
            field = getattr(doctor, field_name)
            if _is_missing(field.value):
                continue
            approved = db.is_official_branch_url(field.source_url, rule)
            if field_name != "hospital_association":
                approved = approved or db.is_official_doctor_profile_url(
                    field.source_url,
                    rule,
                )
            if approved:
                continue

            old_field = (
                getattr(previous, field_name)
                if previous is not None
                else Evidence()
            )
            if field.value != old_field.value:
                findings.append({
                    "doctor": doctor.name.value,
                    "field": field_name,
                    "value": field.value,
                    "source_url": field.source_url,
                })
            setattr(doctor, field_name, old_field)

        doctor.source_urls = [
            source_url
            for source_url in doctor.source_urls
            if (
                db.is_official_branch_url(source_url, rule)
                or db.is_official_doctor_profile_url(source_url, rule)
            )
        ]
    return findings


def _validate_non_worsening(
    original: Hospital,
    candidate: Hospital,
    hospital_urls: list[str],
    doctor_urls: list[str],
):
    baseline = validate_hospital(
        original,
        hospital_urls,
        doctor_urls,
    )
    updated = validate_hospital(
        candidate,
        hospital_urls,
        doctor_urls,
    )
    baseline_errors = set(baseline["errors"])
    new_errors = [
        error
        for error in updated["errors"]
        if error not in baseline_errors
    ]
    return updated, new_errors


def _research_record(row) -> dict:
    original = Hospital.model_validate(json.loads(row["hospital_data"]))
    candidate = original.model_copy(deep=True)
    research_errors = []
    review_only_findings = []
    search_counts = {
        "successful": 0,
        "failed": 0,
    }

    try:
        hospital_report = research_missing_hospital_fields(
            candidate,
            original,
        )
        search_counts["successful"] += hospital_report[
            "successful_searches"
        ]
        search_counts["failed"] += hospital_report["failed_searches"]
        hospital_results = hospital_report["results"]
        _merge_hospital_search_results(candidate, hospital_results)

        doctor_report = research_doctors_for_hospital(
            original.hospital_name.value,
            return_report=True,
        )
        search_counts["successful"] += doctor_report[
            "successful_searches"
        ]
        search_counts["failed"] += doctor_report["failed_searches"]
        doctor_results = list(doctor_report["results"])

        extracted_doctors = extract_doctors_for_hospital(
            original.hospital_name.value,
            doctor_results,
        )
        present_keys = {
            _doctor_key(doctor.name.value)
            for doctor in extracted_doctors
        }
        detail_targets = list(extracted_doctors)
        detail_targets.extend(
            doctor.model_copy(deep=True)
            for doctor in original.doctors
            if _doctor_key(doctor.name.value) not in present_keys
        )

        detail_report = research_missing_doctor_fields(
            original.hospital_name.value,
            detail_targets,
            original.doctors,
        )
        search_counts["successful"] += detail_report[
            "successful_searches"
        ]
        search_counts["failed"] += detail_report["failed_searches"]
        doctor_results.extend(detail_report["results"])
        enrich_doctor_details(detail_targets, detail_report["results"])

        proposed_doctors = db.merge_general_doctors(
            original.doctors,
            detail_targets,
        )
        candidate.doctors = proposed_doctors

        if original.hospital_name.value.strip().casefold() in db.ROSTER_RULES:
            if db.get_verified_branch_doctors(candidate) is None:
                review_only_findings.extend(
                    _sanitize_roster_sources(original, candidate)
                )
                if db.get_verified_branch_doctors(candidate) is None:
                    review_only_findings.extend(
                        _doctor_findings(original, candidate)
                    )
                    candidate.doctors = original.doctors
                    research_errors.append(
                        "Doctor changes withheld: the complete roster did "
                        "not pass official branch-source verification."
                    )

        if search_counts["failed"]:
            research_errors.append(
                f"{search_counts['failed']} search requests failed; "
                "results may be incomplete."
            )

        existing_hospital_urls, existing_doctor_urls = _evidence_urls(
            original
        )
        candidate_hospital_urls, candidate_doctor_urls = _evidence_urls(
            candidate
        )
        hospital_urls = existing_hospital_urls | candidate_hospital_urls
        hospital_urls.update(
            result["url"]
            for result in hospital_results
            if result.get("url")
        )
        doctor_urls = existing_doctor_urls | candidate_doctor_urls
        doctor_urls.update(
            result["url"]
            for result in doctor_results
            if result.get("url")
        )

        validation, new_validation_errors = _validate_non_worsening(
            original,
            candidate,
            sorted(hospital_urls),
            sorted(doctor_urls),
        )
        if new_validation_errors:
            if candidate.doctors != original.doctors:
                review_only_findings.extend(
                    _doctor_findings(original, candidate)
                )
                candidate.doctors = original.doctors
                validation, new_validation_errors = _validate_non_worsening(
                    original,
                    candidate,
                    sorted(hospital_urls),
                    sorted(doctor_urls),
                )
                research_errors.append(
                    "Doctor changes withheld because the proposed doctor "
                    "evidence did not pass validation."
                )
            if new_validation_errors:
                research_errors.extend(new_validation_errors)
                candidate = original.model_copy(deep=True)
        if validation["errors"] and not new_validation_errors:
            research_errors.append(
                "Existing validation findings were unchanged: "
                + "; ".join(validation["errors"])
            )

        changes = _change_summary(original, candidate)
        status = "PROPOSED" if changes else (
            "BLOCKED" if research_errors else "NO_CHANGE"
        )
        return {
            "id": row["id"],
            "hospital_name": row["hospital_name"],
            "status": status,
            "changes": changes,
            "errors": research_errors,
            "review_only_findings": review_only_findings,
            "search_counts": search_counts,
            "sources": _changed_source_urls(original, candidate),
            "updated_data": candidate.model_dump(mode="json"),
            "hospital_urls": sorted(hospital_urls),
            "doctor_urls": sorted(doctor_urls),
        }
    except Exception as error:
        return {
            "id": row["id"],
            "hospital_name": row["hospital_name"],
            "status": "BLOCKED",
            "changes": [],
            "errors": [
                f"Research or extraction failed: "
                f"{type(error).__name__}: {error}"
            ],
            "review_only_findings": review_only_findings,
            "search_counts": search_counts,
            "sources": [],
            "updated_data": original.model_dump(mode="json"),
            "hospital_urls": [],
            "doctor_urls": [],
        }


def create_refresh_plan(database_path: Path = DATABASE_PATH) -> dict:
    """Research saved records and return a non-mutating proposal."""
    database_path, rows, fingerprint = _read_snapshot(database_path)
    canonical_counts = {}
    for row in rows:
        key = db.canonical_hospital_key(row["hospital_name"])
        canonical_counts[key] = canonical_counts.get(key, 0) + 1

    entries = []
    for row in rows:
        entry = _research_record(row)
        key = db.canonical_hospital_key(row["hospital_name"])
        if canonical_counts[key] > 1:
            entry["status"] = "BLOCKED"
            entry["changes"] = []
            entry["errors"].append(
                "Canonical hospital identity is duplicated in the database; "
                "no update is proposed."
            )
            entry["updated_data"] = Hospital.model_validate(
                json.loads(row["hospital_data"])
            ).model_dump(mode="json")
        entries.append(entry)

    return {
        "version": PLAN_VERSION,
        "database_path": str(database_path),
        "database_fingerprint": fingerprint,
        "entries": entries,
        "proposals": [
            entry
            for entry in entries
            if entry["status"] == "PROPOSED"
        ],
    }


def _load_rows_for_apply(connection):
    return connection.execute(
        """
        SELECT id, hospital_name, hospital_data, content_hash, updated_at
        FROM hospitals
        ORDER BY id
        """
    ).fetchall()


def apply_refresh_plan(
    plan_path: Path,
    database_path: Path = DATABASE_PATH,
) -> int:
    """Apply a reviewed plan only if its source database is unchanged."""
    plan_path = Path(plan_path).resolve(strict=True)
    database_path = Path(database_path).resolve(strict=True)
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan.get("version") != PLAN_VERSION:
        raise ValueError("Unsupported refresh plan version.")
    if Path(plan.get("database_path", "")).resolve() != database_path:
        raise ValueError("Refresh plan targets a different database.")

    proposals = plan.get("proposals")
    if not isinstance(proposals, list):
        raise ValueError("Refresh plan has no valid proposals list.")

    ids = [proposal.get("id") for proposal in proposals]
    if len(ids) != len(set(ids)):
        raise ValueError("Refresh plan contains duplicate hospital IDs.")

    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("BEGIN IMMEDIATE")
        rows = _load_rows_for_apply(connection)
        if _record_fingerprint(rows) != plan.get("database_fingerprint"):
            raise RuntimeError(
                "Database changed after the plan was created; "
                "create a new dry-run plan."
            )

        records_by_id = {row["id"]: row for row in rows}
        proposed_keys = set()
        updates = []
        for proposal in proposals:
            record_id = proposal.get("id")
            row = records_by_id.get(record_id)
            if row is None:
                raise RuntimeError(
                    f"Proposed hospital ID no longer exists: {record_id}"
                )
            hospital = Hospital.model_validate(proposal["updated_data"])
            if proposal.get("status") != "PROPOSED":
                raise ValueError(
                    f"Hospital {row['hospital_name']} is not marked "
                    "PROPOSED in the review plan."
                )
            if not proposal.get("changes"):
                raise ValueError(
                    f"Hospital {row['hospital_name']} has no reviewed changes."
                )
            original = Hospital.model_validate(
                json.loads(row["hospital_data"])
            )
            _ensure_existing_information_preserved(original, hospital)
            canonical_key = db.canonical_hospital_key(
                hospital.hospital_name.value
            )
            if canonical_key in proposed_keys:
                raise ValueError(
                    "Refresh plan contains duplicate hospital identities."
                )
            proposed_keys.add(canonical_key)
            matching_rows = [
                existing
                for existing in rows
                if db.canonical_hospital_key(existing["hospital_name"])
                == canonical_key
            ]
            if len(matching_rows) != 1 or matching_rows[0]["id"] != record_id:
                raise RuntimeError(
                    "Hospital identity is ambiguous; no records were updated."
                )
            if len({
                _doctor_key(doctor.name.value)
                for doctor in hospital.doctors
            }) != len(hospital.doctors):
                raise ValueError(
                    f"Duplicate doctor identities in proposal for "
                    f"{row['hospital_name']}."
                )

            validation, new_validation_errors = _validate_non_worsening(
                original,
                hospital,
                proposal.get("hospital_urls", []),
                proposal.get("doctor_urls", []),
            )
            if new_validation_errors:
                raise ValueError(
                    f"Proposal introduces validation errors for "
                    f"{row['hospital_name']}: "
                    + "; ".join(new_validation_errors)
                )
            if (
                row["hospital_name"].strip().casefold() in db.ROSTER_RULES
                and db.get_verified_branch_doctors(hospital) is None
            ):
                raise ValueError(
                    f"Proposal failed official roster verification for "
                    f"{row['hospital_name']}."
                )

            data = hospital.model_dump(mode="json")
            updates.append((
                json.dumps(data, ensure_ascii=False),
                db.calculate_content_hash(data),
                datetime.now().astimezone().isoformat(),
                record_id,
            ))

        for update in updates:
            connection.execute(
                """
                UPDATE hospitals
                SET hospital_data = ?, content_hash = ?, updated_at = ?
                WHERE id = ?
                """,
                update,
            )
        connection.commit()
        return len(updates)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def print_plan_summary(plan: dict) -> None:
    entries = plan["entries"]
    proposals = plan["proposals"]
    blocked = sum(entry["status"] == "BLOCKED" for entry in entries)
    successful_searches = sum(
        entry["search_counts"]["successful"]
        for entry in entries
    )
    failed_searches = sum(
        entry["search_counts"]["failed"]
        for entry in entries
    )
    print(
        f"Saved hospitals reviewed: {len(entries)}; "
        f"proposed updates: {len(proposals)}; blocked: {blocked}; "
        f"searches succeeded: {successful_searches}; "
        f"searches failed: {failed_searches}"
    )
    for entry in entries:
        print(f"\n{entry['status']}: {entry['hospital_name']}")
        for change in entry["changes"]:
            print(f"  - {change}")
        for source in entry.get("sources", []):
            print(f"    Source: {source}")
        for error in entry["errors"]:
            print(f"  ! {error}")
        for finding in entry.get("review_only_findings", []):
            print(
                f"  ? UNVERIFIED (not applied): {finding['doctor']} "
                f"{finding['field']} = {finding['value']} "
                f"[{finding['source_url'] or 'no source URL'}]"
            )
    print(
        "\nNo database updates, email delivery, daily workflow, or "
        "archive operations were performed."
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Research missing information for existing records. "
            "This command does not run the daily workflow."
        )
    )
    parser.add_argument(
        "--apply",
        type=Path,
        metavar="PLAN",
        help="apply a previously reviewed plan if the database is unchanged",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="research and display a proposed-change summary (the default)",
    )
    parser.add_argument(
        "--plan-out",
        type=Path,
        help="save a dry-run plan to a new file for later review/application",
    )
    arguments = parser.parse_args(argv)

    if arguments.apply:
        if arguments.plan_out or arguments.dry_run:
            parser.error("--apply cannot be combined with dry-run options.")
        count = apply_refresh_plan(arguments.apply)
        print(f"Updated existing hospital records: {count}")
        return 0

    plan = create_refresh_plan()
    print_plan_summary(plan)
    if arguments.plan_out:
        output_path = arguments.plan_out.resolve()
        if output_path.exists():
            raise FileExistsError(
                f"Refusing to overwrite existing plan: {output_path}"
            )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(plan, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\nReview plan saved to: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
