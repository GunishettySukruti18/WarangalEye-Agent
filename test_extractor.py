
from tools.web_search import search_eye_hospitals
from agents.extractor import extract_hospitals

# Get web search results
results = search_eye_hospitals()

# Limit this first test to two results
test_results = results[:1]

# Extract hospital information using Gemini
hospitals = extract_hospitals(test_results)

print("\n========== EXTRACTED HOSPITALS ==========")

for hospital in hospitals:
    print("\nHospital:", hospital.hospital_name.value)
    print("Address:", hospital.address.value)
    print("Contact:", hospital.contact_number.value)
    print("Website:", hospital.website.value)
    print("Facilities:")

    for facility in hospital.facilities:
        print("-", facility.value)

    print("Doctors found:", len(hospital.doctors))

print("\nTotal hospitals extracted:", len(hospitals))
