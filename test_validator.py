
from schemas.hospital import Hospital
from schemas.doctor import Evidence
from agents.validator import validate_hospital

# Create sample hospital information
hospital = Hospital(
    hospital_name=Evidence(
        value="Sharat Maxivision Super Speciality Eye Hospitals",
        source_url="https://www.maxivisioneyehospital.com/branches/warangal",
        confidence="high"
    ),
    address=Evidence(
        value="Warangal, Telangana",
        source_url="https://www.maxivisioneyehospital.com/branches/warangal",
        confidence="high"
    ),
    source_urls=[
        "https://www.maxivisioneyehospital.com/branches/warangal"
    ]
)

# Approved source URLs
allowed_urls = [
    "https://www.maxivisioneyehospital.com/branches/warangal"
]

# Validate hospital
result = validate_hospital(hospital, allowed_urls)

print("\n========== VALIDATION RESULT ==========")
print("Valid:", result["valid"])
print("Errors:", result["errors"])
