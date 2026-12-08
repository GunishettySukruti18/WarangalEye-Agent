
from database.db import get_all_hospitals
from schemas.hospital import Hospital
from agents.writer import generate_email_digest

# Retrieve hospital records from SQLite
saved_hospitals = get_all_hospitals()

# Convert database records into Hospital objects
hospitals = [
    Hospital.model_validate(item["hospital_data"])
    for item in saved_hospitals
]

# Generate HTML email
html_content = generate_email_digest(hospitals)

# Save the generated email
with open("daily_digest.html", "w", encoding="utf-8") as file:
    file.write(html_content)

print("\n========== WRITER AGENT RESULT ==========")
print("Hospitals included:", len(hospitals))
print("HTML email generated successfully!")
print("File saved as: daily_digest.html")
