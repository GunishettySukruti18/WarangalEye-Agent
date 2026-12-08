
"""
Web research tool for WarangalEye Agent.
Uses Tavily to search for eye hospitals and doctors.
"""

from tavily import TavilyClient
from config.settings import TAVILY_API_KEY


def get_search_client():
    """Create a Tavily search client."""

    if not TAVILY_API_KEY:
        raise ValueError("TAVILY_API_KEY is missing from .env")

    return TavilyClient(api_key=TAVILY_API_KEY)


def search_web(query: str, max_results: int = 5):
    """
    Search the web and return results with source URLs.
    """

    client = get_search_client()

    try:
        response = client.search(
            query=query,
            max_results=max_results,
            search_depth="advanced"
        )

        results = []

        for item in response.get("results", []):
            results.append({
                "title": item.get("title", "Not available"),
                "url": item.get("url", ""),
                "content": item.get("content", ""),
                "score": item.get("score", 0)
            })

        return results

    except Exception as error:
        print(f"Web search failed: {error}")
        return []


def search_eye_hospitals():
    """Search specifically for eye hospitals in Warangal."""

    queries = [
        "Eye hospitals in Warangal Telangana India",
        "Ophthalmologists and eye doctors in Warangal Telangana",
        "Eye hospital services and facilities in Warangal"
    ]

    all_results = []

    for query in queries:
        print(f"\nSearching: {query}")

        results = search_web(query, max_results=5)

        all_results.extend(results)

    # Remove duplicate results using their URLs
    unique_results = {}
    for result in all_results:
        if result["url"]:
            unique_results[result["url"]] = result

    return list(unique_results.values())
