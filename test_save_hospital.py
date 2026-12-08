
from tools.web_search import search_eye_hospitals
from agents.extractor import extract_hospitals
from database.db import initialize_database, save_hospital, get_all_hospitals

print("Starting WarangalEye Agent...")

# Initialize database
initialize_database()

# Search for hospitals
results = search_eye_hospitals()

# Extract only the first result for this test
hospitals = extract_hospitals(results[:1])

# Save extracted hospitals
for hospital in hospitals:
    save_hospital(hospital)

# Display saved records
saved_hospitals = get_all_hospitals()

print("\n========== DATABASE RECORDS ==========")

for item in saved_hospitals:
    print("Hospital:", item["hospital_name"])

print("\nTotal hospitals stored:", len(saved_hospitals))
