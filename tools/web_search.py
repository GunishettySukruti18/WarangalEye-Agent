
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


def search_web(
    query: str,
    max_results: int = 5,
    raise_errors: bool = False
):
    """
    Search the web and return results with source URLs.
    """


    try:
        client = get_search_client()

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

        if raise_errors:
            raise

        return []



def search_eye_hospitals():
    """Search for eye hospitals and report search failures."""

    queries = [
        "Eye hospitals in Warangal Telangana India",
        "Ophthalmologists and eye doctors in Warangal Telangana",
        "Eye hospital services and facilities in Warangal",
        "Apollo Reach NSR Hospital Warangal ophthalmology eye department"
    ]

    all_results = []
    successful_searches = 0
    failed_searches = 0

    for query in queries:
        print(f"\nSearching: {query}")

        try:
            results = search_web(
                query,
                max_results=5,
                raise_errors=True
            )

            successful_searches += 1
            all_results.extend(results)

        except Exception as error:
            failed_searches += 1
            print(f"Search failed for query: {error}")

    # Remove duplicate URLs.
    unique_results = {}

    for result in all_results:
        url = result.get("url", "").strip()

        if url:
            unique_results[url] = result

    return {
        "results": list(unique_results.values()),
        "successful_searches": successful_searches,
        "failed_searches": failed_searches
    }
