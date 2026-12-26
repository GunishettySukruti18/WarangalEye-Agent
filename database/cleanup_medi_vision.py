
import json
from database.db import get_connection

HOSPITAL_ID = 5

def clean_medi_vision():
    conn = get_connection()

    try:
        conn.execute("BEGIN")

        row = conn.execute(
            "SELECT hospital_data FROM hospitals WHERE id = ?",
            (HOSPITAL_ID,)
        ).fetchone()

        if not row:
            raise ValueError("MediVision hospital record not found.")

        data = json.loads(row["hospital_data"])

        # Keep only the clean, identifiable doctor records.
        allowed_names = {
            "dr. prem prakash reddy",
            "dr. anusha poreddy",
            "dr. a. vani reddy",
            "dr. b. venu gopal",
            "dr. i. padmasree",
            "dr. c. anuradha",
        }

        cleaned_doctors = []
        seen = set()

        for doctor in data.get("doctors", []):
            name = doctor.get("name", {}).get("value", "").strip()
            key = name.lower()

            if key not in allowed_names or key in seen:
                continue

            seen.add(key)
            cleaned_doctors.append(doctor)

        # Remove the unverified Ravi Kumar Reddy association
        # and duplicate/concatenated name variants.
        data["doctors"] = cleaned_doctors

        conn.execute(
            "UPDATE hospitals SET hospital_data = ? WHERE id = ?",
            (json.dumps(data, ensure_ascii=False), HOSPITAL_ID)
        )

        conn.commit()

        print("MediVision cleanup completed.")
        print("Doctors retained:", len(cleaned_doctors))

        for doctor in cleaned_doctors:
            print("-", doctor["name"]["value"])

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    clean_medi_vision()

import json
import hashlib
from datetime import datetime

from database.db import get_connection

HOSPITAL_ID = 5
SOURCE = "https://www.medivisioneyecare.com/eye-hospital-in-warangal"

# Exact old name -> clean name
NAME_FIXES = {
    "Dr. Prem Prakash ReddyMSSr.": "Dr. Prem Prakash Reddy",
    "Dr. Anusha PoreddyDNBDirector": "Dr. Anusha Poreddy",
    "Dr. A. Vani ReddyDOSenior": "Dr. A. Vani Reddy",
    "Dr. B. Venu GopalDOCataract": "Dr. B. Venu Gopal",
    "Dr. I. PadmasreeDOConsultant Ophthalmologist": "Dr. I. Padmasree",
    "Dr. C. AnuradhaDO": "Dr. C. Anuradha",
}

def clean_medi_vision():
    conn = get_connection()

    try:
        conn.execute("BEGIN")

        row = conn.execute(
            "SELECT hospital_data FROM hospitals WHERE id = ?",
            (HOSPITAL_ID,)
        ).fetchone()

        if not row:
            raise ValueError("MediVision record not found.")

        data = json.loads(row["hospital_data"])
        doctors_by_name = {}

        for doctor in data.get("doctors", []):
            old_name = doctor.get("name", {}).get("value", "").strip()
            clean_name = NAME_FIXES.get(old_name, old_name)

            # Keep only doctors supported by the official Warangal page.
            if SOURCE not in doctor.get("source_urls", []):
                continue

            if clean_name not in set(NAME_FIXES.values()):
                continue

            doctor["name"]["value"] = clean_name
            doctor["name"]["source_url"] = SOURCE

            # Prefer the entry with more complete specialization evidence.
            existing = doctors_by_name.get(clean_name)

            if existing is None:
                doctors_by_name[clean_name] = doctor
            else:
                old_spec = existing.get("specialization", {}).get("value", "")
                new_spec = doctor.get("specialization", {}).get("value", "")

                if (
                    old_spec == "Not available"
                    and new_spec != "Not available"
                ):
                    doctors_by_name[clean_name] = doctor

        data["doctors"] = list(doctors_by_name.values())

        hospital_json = json.dumps(data, ensure_ascii=False)

        content_hash = hashlib.sha256(
            hospital_json.encode("utf-8")
        ).hexdigest()

        current_time = datetime.now().astimezone().isoformat()

        conn.execute(
            """
            UPDATE hospitals
            SET hospital_data = ?,
                content_hash = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (hospital_json, content_hash, current_time, HOSPITAL_ID)
        )

        conn.commit()

        print("MediVision cleanup completed.")
        print("Doctors retained:", len(data["doctors"]))

        for doctor in data["doctors"]:
            print("-", doctor["name"]["value"])

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    clean_medi_vision()
