
from schemas.hospital import Hospital
from database.db import get_all_hospitals
from agents.change_detector import detect_hospital_changes

# Get the actual saved hospital
saved_hospitals = get_all_hospitals()

if not saved_hospitals:
    print("No hospital records found in database.")

else:
    # Load the saved hospital information
    hospital_data = saved_hospitals[0]["hospital_data"]
    hospital = Hospital.model_validate(hospital_data)

    # Detect changes
    result = detect_hospital_changes(hospital)

    print("\n========== CHANGE DETECTION RESULT ==========")
    print("Hospital:", result["hospital_name"])
    print("Status:", result["status"])
    print("Changes:")

    for change in result["changes"]:
        print("-", change)
