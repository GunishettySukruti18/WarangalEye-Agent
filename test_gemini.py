from agents.extractor import get_gemini_client
from config.settings import GEMINI_MODEL

print("Selected model:", GEMINI_MODEL)
print("Testing Gemini connection...")

try:
    client = get_gemini_client()

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents="Reply with only the word SUCCESS."
    )

    print("Gemini response:", response.text)
    print("Connection successful!")

except Exception as error:
    print("Gemini connection failed!")
    print("Error:", repr(error))