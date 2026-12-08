
from tools.web_search import search_eye_hospitals

results = search_eye_hospitals()

print("\n========== SEARCH RESULTS ==========")

for index, result in enumerate(results, start=1):
    print(f"\n{index}. {result['title']}")
    print("URL:", result["url"])
    print("Content:", result["content"][:250])

print("\nTotal unique results:", len(results))
