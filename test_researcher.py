
from agents.researcher import research_all

print("\n========== WARANGALEYE RESEARCH TEST ==========")

results = research_all()

print("\n========== HOSPITAL SEARCH RESULTS ==========")
print("Total hospital results:", len(results["hospital_results"]))

for item in results["hospital_results"]:
    print("-", item["title"])
    print("  URL:", item["url"])

print("\n========== DOCTOR SEARCH RESULTS ==========")
print("Total doctor results:", len(results["doctor_results"]))

for item in results["doctor_results"]:
    print("-", item["title"])
    print("  URL:", item["url"])
