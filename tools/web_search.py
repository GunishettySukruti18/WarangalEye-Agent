
"""
Web research tool for WarangalEye Agent.
Uses Tavily to search for eye hospitals and doctors.
"""

from tavily import TavilyClient
from config.settings import TAVILY_API_KEY
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def normalize_search_url(url: str) -> str:
    """Normalize a result URL for stable deduplication."""

    if not isinstance(url, str):
        return ""

    try:
        parts = urlsplit(url.strip())
        if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
            return ""

        host = parts.netloc.lower()
        if host.startswith("www."):
            host = host[4:]

        tracked_parameters = {
            "utm_source", "utm_medium", "utm_campaign", "utm_term",
            "utm_content", "fbclid", "gclid",
        }
        query = urlencode([
            (key, value)
            for key, value in parse_qsl(parts.query, keep_blank_values=True)
            if key.lower() not in tracked_parameters
        ])
        path = parts.path.rstrip("/") or "/"

        return urlunsplit((parts.scheme.lower(), host, path, query, ""))
    except (TypeError, ValueError):
        return ""


def normalize_and_deduplicate_results(results):
    """Normalize and deduplicate search results by destination URL."""

    unique_results = {}
    for result in results or []:
        if not isinstance(result, dict):
            continue

        normalized_url = normalize_search_url(result.get("url", ""))
        if not normalized_url:
            continue

        if normalized_url not in unique_results:
            normalized = dict(result)
            normalized["url"] = normalized_url
            unique_results[normalized_url] = normalized

    return list(unique_results.values())


def get_search_client():
    """Create a Tavily search client."""

    if not TAVILY_API_KEY:
        raise ValueError("TAVILY_API_KEY is missing from .env")

    return TavilyClient(api_key=TAVILY_API_KEY)


def search_web(
    query: str,
    max_results: int = 5,
    raise_errors: bool = False,
    preferred_domains: list[str] | None = None,
):
    """
    Search the web and return results with source URLs.
    """


    try:
        client = get_search_client()

        search_options = {
            "query": query,
            "max_results": max_results,
            "search_depth": "advanced",
            "include_raw_content": "text",
        }
        if preferred_domains:
            search_options["include_domains"] = preferred_domains
            search_options["include_domains_mode"] = "prefer"
        response = client.search(**search_options)

        results = []

        for item in response.get("results", []):
            results.append({
                "title": item.get("title", "Not available"),
                "url": item.get("url", ""),
                "content": item.get("content", ""),
                "raw_content": item.get("raw_content", ""),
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
        "Official eye hospital branch Warangal Telangana",
        "Ophthalmologist eye doctor official hospital Warangal",
        "Apollo Reach NSR Hospital Warangal ophthalmology department"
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
        normalized_url = normalize_search_url(result.get("url", ""))
        if normalized_url:
            if normalized_url not in unique_results:
                result = dict(result)
                result["url"] = normalized_url
                unique_results[normalized_url] = result

    return {
        "results": list(unique_results.values()),
        "successful_searches": successful_searches,
        "failed_searches": failed_searches
    }
