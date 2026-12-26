"""Safely remove retired JSON fields from an explicitly selected database."""

import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config.settings import DATABASE_PATH
from database.db import calculate_content_hash


HOSPITAL_FIELDS_TO_REMOVE = (
    "google_maps_link",
    "appointment_booking_link",
    "rating",
    "rating_reviews",
    "emergency_services",
)
DOCTOR_FIELDS_TO_REMOVE = (
    "qualification",
    "booking_link",
    "consultation_fee",
)
ACTIVE_DATABASE_PATH = Path(DATABASE_PATH).resolve()
BACKUP_DIRECTORY = Path(__file__).resolve().parent / "backups"
AUTHORIZED_BACKUP_PATH = (
    Path(__file__).resolve().parent
    / "backups"
    / "warangaleye_pre_active_migration_20261216_112619.db"
).resolve()
AUTHORIZED_BACKUP_SHA256 = (
    "f6b563c942fea9ee458414229b9390ec43d00700c5da8341749f65d8511c2f6f"
)
REQUIRED_COLUMNS = {
    "id",
    "hospital_name",
    "hospital_data",
    "content_hash",
    "created_at",
    "updated_at",
}


def _same_file(first, second):
    return (
        first == second
        or (
            first.exists()
            and second.exists()
            and first.samefile(second)
        )
    )


def _resolve_target(path, *, allow_active=False):
    target = Path(path).expanduser().resolve(strict=True)
    if (
        target == BACKUP_DIRECTORY.resolve()
        or BACKUP_DIRECTORY.resolve() in target.parents
        or _same_file(target, AUTHORIZED_BACKUP_PATH.resolve())
    ):
        raise ValueError(
            "Refusing to migrate a database backup."
        )
    if not target.is_file():
        raise ValueError(f"Database path is not a file: {target}")
    is_active_database = _same_file(target, ACTIVE_DATABASE_PATH)
    if is_active_database and not allow_active:
        raise ValueError(
            "Active database migration requires explicit authorization."
        )
    if allow_active and not is_active_database:
        raise ValueError(
            "--active-migration can only target the configured active database."
        )
    return target


def _connect_readonly(path):
    return sqlite3.connect(
        f"{path.as_uri()}?mode=ro",
        uri=True,
    )


def _ensure_schema(connection):
    columns = {row[1] for row in _schema_signature(connection)}
    if not REQUIRED_COLUMNS.issubset(columns):
        missing = sorted(REQUIRED_COLUMNS - columns)
        raise RuntimeError(
            f"Unsupported hospitals table; missing columns: {missing}"
        )


def _schema_signature(connection):
    return tuple(
        tuple(row)
        for row in connection.execute("PRAGMA table_info(hospitals)")
    )


def _doctor_count(records):
    count = 0
    for record in records:
        doctors = record.get("doctors", [])
        if not isinstance(doctors, list):
            raise ValueError("'doctors' must be a JSON array.")
        count += len(doctors)
    return count


def _remove_fields(record):
    if not isinstance(record, dict):
        raise ValueError("Hospital JSON must be an object.")

    removed_counts = {
        **{field: 0 for field in HOSPITAL_FIELDS_TO_REMOVE},
        **{field: 0 for field in DOCTOR_FIELDS_TO_REMOVE},
    }

    for field in HOSPITAL_FIELDS_TO_REMOVE:
        if field in record:
            del record[field]
            removed_counts[field] += 1

    doctors = record.get("doctors", [])
    if not isinstance(doctors, list):
        raise ValueError("'doctors' must be a JSON array.")

    for doctor in doctors:
        if not isinstance(doctor, dict):
            raise ValueError("Each doctor record must be a JSON object.")
        for field in DOCTOR_FIELDS_TO_REMOVE:
            if field in doctor:
                del doctor[field]
                removed_counts[field] += 1

    return removed_counts


def _read_rows(connection):
    return connection.execute(
        """
        SELECT id, hospital_name, hospital_data, content_hash,
               created_at, updated_at
        FROM hospitals
        ORDER BY id
        """
    ).fetchall()


def _sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_verified_snapshot(connection, label):
    _ensure_schema(connection)
    integrity = connection.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0]
    if integrity != "ok":
        raise RuntimeError(
            f"{label} SQLite integrity check failed: {integrity}"
        )

    rows = _read_rows(connection)
    records = []
    doctor_count = 0
    for row in rows:
        data = json.loads(row["hospital_data"])
        if not isinstance(data, dict):
            raise ValueError(
                f"Hospital JSON in record {row['id']} must be an object."
            )
        doctor_count += _doctor_count([data])
        if row["content_hash"] != calculate_content_hash(data):
            raise RuntimeError(
                f"{label} content hash mismatch in record {row['id']}."
            )
        records.append({
            "id": row["id"],
            "hospital_name": row["hospital_name"],
            "hospital_data": data,
            "content_hash": row["content_hash"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        })

    return {
        "integrity_check": integrity,
        "schema": _schema_signature(connection),
        "hospital_count": len(records),
        "doctor_count": doctor_count,
        "records": records,
    }


def _verify_authorized_backup(
    backup_path,
    supplied_sha256,
    active_target,
):
    if backup_path is None or supplied_sha256 is None:
        raise ValueError(
            "Active migration requires --verified-backup and "
            "--backup-sha256."
        )

    backup = Path(backup_path).expanduser().resolve(strict=True)
    authorized_backup = AUTHORIZED_BACKUP_PATH.resolve(strict=True)
    if backup != authorized_backup:
        raise ValueError(
            "Backup path does not match the specifically authorized backup."
        )
    if _same_file(backup, active_target):
        raise ValueError(
            "The verified backup cannot be used as the migration target."
        )
    if supplied_sha256 != AUTHORIZED_BACKUP_SHA256:
        raise ValueError(
            "Supplied backup SHA-256 does not match the authorized value."
        )

    actual_sha256 = _sha256_file(backup)
    if actual_sha256 != AUTHORIZED_BACKUP_SHA256:
        raise RuntimeError(
            "Verified backup SHA-256 does not match the authorized value."
        )

    connection = _connect_readonly(backup)
    connection.row_factory = sqlite3.Row
    try:
        snapshot = _read_verified_snapshot(
            connection,
            "Verified backup",
        )
    finally:
        connection.close()

    if _sha256_file(backup) != actual_sha256:
        raise RuntimeError("Verified backup changed during verification.")

    return backup, actual_sha256, snapshot


def _verify_active_matches_backup(connection, backup_snapshot):
    active_snapshot = _read_verified_snapshot(
        connection,
        "Active database",
    )
    if active_snapshot["schema"] != backup_snapshot["schema"]:
        raise RuntimeError(
            "Active database schema does not match the verified backup; "
            "migration aborted."
        )
    if (
        active_snapshot["hospital_count"]
        != backup_snapshot["hospital_count"]
        or active_snapshot["doctor_count"]
        != backup_snapshot["doctor_count"]
        or active_snapshot["records"] != backup_snapshot["records"]
    ):
        raise RuntimeError(
            "Active database logical records or metadata do not match "
            "the verified backup; migration aborted."
        )
    return active_snapshot


def _verify_transaction(connection, expected_records):
    integrity = connection.execute(
        "PRAGMA integrity_check"
    ).fetchone()[0]
    if integrity != "ok":
        raise RuntimeError(f"SQLite integrity check failed: {integrity}")

    rows = _read_rows(connection)
    if len(rows) != len(expected_records):
        raise RuntimeError("Hospital count changed during migration.")

    actual_records = []
    for row in rows:
        expected = expected_records[row["id"]]
        data = json.loads(row["hospital_data"])
        if data != expected["hospital_data"]:
            raise RuntimeError(
                f"Unexpected JSON change in hospital record {row['id']}."
            )
        if row["hospital_name"] != expected["hospital_name"]:
            raise RuntimeError(
                f"Hospital name changed in record {row['id']}."
            )
        if row["created_at"] != expected["created_at"]:
            raise RuntimeError(
                f"Creation timestamp changed in record {row['id']}."
            )
        if row["updated_at"] != expected["updated_at"]:
            raise RuntimeError(
                f"Update timestamp changed in record {row['id']}."
            )
        if row["content_hash"] != calculate_content_hash(data):
            raise RuntimeError(
                f"Content hash mismatch in hospital record {row['id']}."
            )

        if any(field in data for field in HOSPITAL_FIELDS_TO_REMOVE):
            raise RuntimeError(
                f"Removed hospital field remains in record {row['id']}."
            )
        for doctor in data.get("doctors", []):
            if any(field in doctor for field in DOCTOR_FIELDS_TO_REMOVE):
                raise RuntimeError(
                    f"Removed doctor field remains in record {row['id']}."
                )
        actual_records.append(data)

    return integrity, len(rows), _doctor_count(actual_records)


def migrate_database(
    database_path,
    *,
    apply=False,
    active_migration=False,
    verified_backup_path=None,
    backup_sha256=None,
):
    """Migrate one explicitly supplied database in a single transaction."""

    target = _resolve_target(
        database_path,
        allow_active=active_migration,
    )
    is_active_database = _same_file(target, ACTIVE_DATABASE_PATH)
    if active_migration and not is_active_database:
        raise ValueError(
            "--active-migration can only target the configured active database."
        )
    if is_active_database and not apply:
        raise ValueError(
            "Active migration requires explicit --apply authorization."
        )
    if not is_active_database and (
        verified_backup_path is not None or backup_sha256 is not None
    ):
        raise ValueError(
            "Backup authorization arguments are only valid for active migration."
        )
    verified_backup_sha256 = None
    backup_snapshot = None
    if is_active_database:
        _, verified_backup_sha256, backup_snapshot = (
            _verify_authorized_backup(
                verified_backup_path,
                backup_sha256,
                target,
            )
        )

    connection = sqlite3.connect(target)
    connection.row_factory = sqlite3.Row
    try:
        _ensure_schema(connection)
        initial_integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]
        if initial_integrity != "ok":
            raise RuntimeError(
                f"Source SQLite integrity check failed: {initial_integrity}"
            )

        connection.execute("BEGIN IMMEDIATE")
        if is_active_database:
            _verify_active_matches_backup(
                connection,
                backup_snapshot,
            )

        rows = _read_rows(connection)
        expected_records = {}
        removed_counts = {
            **{field: 0 for field in HOSPITAL_FIELDS_TO_REMOVE},
            **{field: 0 for field in DOCTOR_FIELDS_TO_REMOVE},
        }
        doctors_before = 0
        updated_rows = 0

        for row in rows:
            original_data = json.loads(row["hospital_data"])
            if not isinstance(original_data, dict):
                raise ValueError(
                    f"Hospital JSON in record {row['id']} must be an object."
                )

            doctors_before += _doctor_count([original_data])

            migrated_data = json.loads(
                json.dumps(original_data, ensure_ascii=False)
            )
            record_removed_counts = _remove_fields(migrated_data)
            for field, count in record_removed_counts.items():
                removed_counts[field] += count

            serialized_data = json.dumps(
                migrated_data,
                ensure_ascii=False,
            )
            content_hash = calculate_content_hash(migrated_data)

            if (
                serialized_data != row["hospital_data"]
                or content_hash != row["content_hash"]
            ):
                connection.execute(
                    """
                    UPDATE hospitals
                    SET hospital_data = ?, content_hash = ?
                    WHERE id = ?
                    """,
                    (serialized_data, content_hash, row["id"]),
                )
                updated_rows += 1

            expected_records[row["id"]] = {
                "hospital_name": row["hospital_name"],
                "hospital_data": migrated_data,
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }

        integrity, hospital_count, doctors_after = _verify_transaction(
            connection,
            expected_records,
        )
        if doctors_before != doctors_after:
            raise RuntimeError("Doctor count changed during migration.")

        connection.commit()
        return {
            "integrity_check": integrity,
            "hospital_count": hospital_count,
            "doctor_count": doctors_after,
            "updated_rows": updated_rows,
            "removed_key_counts": removed_counts,
            "verified_backup_sha256": verified_backup_sha256,
        }
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def preview_database(database_path):
    """Return a read-only count of fields that would be removed."""

    target = _resolve_target(database_path)
    connection = _connect_readonly(target)
    connection.row_factory = sqlite3.Row
    try:
        _ensure_schema(connection)
        rows = _read_rows(connection)
        removed_counts = {
            **{field: 0 for field in HOSPITAL_FIELDS_TO_REMOVE},
            **{field: 0 for field in DOCTOR_FIELDS_TO_REMOVE},
        }
        parsed_records = []
        for row in rows:
            data = json.loads(row["hospital_data"])
            if not isinstance(data, dict):
                raise ValueError(
                    f"Hospital JSON in record {row['id']} must be an object."
                )
            parsed_records.append(data)
            for field in HOSPITAL_FIELDS_TO_REMOVE:
                removed_counts[field] += field in data
            doctors = data.get("doctors", [])
            if not isinstance(doctors, list):
                raise ValueError("'doctors' must be a JSON array.")
            for doctor in doctors:
                if not isinstance(doctor, dict):
                    raise ValueError(
                        "Each doctor record must be a JSON object."
                    )
                for field in DOCTOR_FIELDS_TO_REMOVE:
                    removed_counts[field] += field in doctor

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]
        if integrity != "ok":
            raise RuntimeError(f"SQLite integrity check failed: {integrity}")
        return {
            "integrity_check": integrity,
            "hospital_count": len(rows),
            "doctor_count": _doctor_count(parsed_records),
            "removed_key_counts": removed_counts,
        }
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Preview or migrate retired hospital and doctor JSON fields. "
            "An explicit database path is required."
        )
    )
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply the migration; without this flag only preview.",
    )
    parser.add_argument(
        "--active-migration",
        action="store_true",
        help="Authorize applying the migration to the configured active database.",
    )
    parser.add_argument(
        "--verified-backup",
        type=Path,
        help="Exact authorized backup path required for active migration.",
    )
    parser.add_argument(
        "--backup-sha256",
        help="Expected SHA-256 of the exact authorized backup.",
    )
    args = parser.parse_args()

    backup_arguments_supplied = (
        args.verified_backup is not None
        or args.backup_sha256 is not None
    )
    if args.active_migration:
        if not args.apply:
            parser.error("--active-migration requires --apply.")
        if args.verified_backup is None or args.backup_sha256 is None:
            parser.error(
                "--active-migration requires --verified-backup and "
                "--backup-sha256."
            )
    elif backup_arguments_supplied:
        parser.error(
            "--verified-backup and --backup-sha256 require "
            "--active-migration."
        )

    try:
        requested_target = args.database.expanduser().resolve(strict=True)
    except OSError as error:
        parser.error(str(error))
    if (
        args.apply
        and _same_file(requested_target, ACTIVE_DATABASE_PATH)
        and not args.active_migration
    ):
        parser.error(
            "The active database requires --active-migration and verified "
            "backup arguments."
        )

    if args.apply:
        result = migrate_database(
            args.database,
            apply=args.apply,
            active_migration=args.active_migration,
            verified_backup_path=args.verified_backup,
            backup_sha256=args.backup_sha256,
        )
    else:
        result = preview_database(args.database)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
