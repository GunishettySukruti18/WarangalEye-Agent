
"""
WarangalEye Agent - API Connection Test

Tests Gemini and Tavily independently.
API keys are loaded securely from .env.
"""

import os
from dotenv import load_dotenv
from google import genai
from tavily import TavilyClient


# Load environment variables
load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


def test_gemini():
    """Test connection to Google Gemini API."""

    print("\nTesting Gemini API...")

    if not GEMINI_API_KEY:
        print("FAILED: Gemini API key not found in .env")
        return False

    try:
        client = genai.Client(api_key=GEMINI_API_KEY)

        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents="Reply with: WarangalEye Agent Gemini connection successful!"
        )

        if response.text:
            print("SUCCESS: Gemini connected!")
            print("Gemini response:", response.text)
            return True

        print("FAILED: Gemini returned an empty response.")
        return False

    except Exception as error:
        print("FAILED: Gemini connection error.")
        print("Error:", str(error))
        return False


def test_tavily():
    """Test connection to Tavily Search API."""

    print("\nTesting Tavily API...")

    if not TAVILY_API_KEY:
        print("FAILED: Tavily API key not found in .env")
        return False

    try:
        client = TavilyClient(api_key=TAVILY_API_KEY)

        response = client.search(
            query="Eye hospitals in Warangal Telangana India",
            max_results=5
        )

        results = response.get("results", [])

        print("SUCCESS: Tavily connected!")
        print(f"Search results found: {len(results)}")

        for index, result in enumerate(results, start=1):
            print(f"\n{index}. {result.get('title', 'Untitled')}")
            print("URL:", result.get("url", "Not available"))

        return True

    except Exception as error:
        print("FAILED: Tavily connection error.")
        print("Error:", str(error))
        return False


if __name__ == "__main__":

    print("=" * 50)
    print("       WARANGALEYE AGENT - API TEST")
    print("=" * 50)

    gemini_status = test_gemini()
    tavily_status = test_tavily()

    print("\n" + "=" * 50)
    print("FINAL CONNECTION REPORT")
    print("=" * 50)

    print("Gemini:", "CONNECTED" if gemini_status else "FAILED")
    print("Tavily:", "CONNECTED" if tavily_status else "FAILED")

    if gemini_status and tavily_status:
        print("\nBoth APIs are working successfully!")
    else:
        print("\nPlease check the failed API configuration.")

    print("=" * 50)
