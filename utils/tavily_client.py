"""Tavily Search — trending topics and research for content generation."""
import requests
from config import config


def search(query: str, max_results: int = 5, search_depth: str = "basic") -> dict:
    """Search using Tavily API."""
    if not config.TAVILY_API_KEY:
        return _fallback_search(query, max_results)

    try:
        from tavily import TavilyClient
        client = TavilyClient(api_key=config.TAVILY_API_KEY)
        response = client.search(
            query=query,
            max_results=max_results,
            search_depth=search_depth,
            include_answer=True,
            include_raw_content=False,
        )
        return {
            "success": True,
            "answer": response.get("answer", ""),
            "results": [
                {
                    "title": r.get("title", ""),
                    "url": r.get("url", ""),
                    "content": r.get("content", "")[:500],
                    "score": r.get("score", 0),
                }
                for r in response.get("results", [])
            ],
        }
    except Exception as e:
        return {"success": False, "error": str(e), "results": []}


def get_trending_topics(industry: str, role: str = "CMO") -> list[dict]:
    """Get trending topics relevant to a specific industry and C-suite role."""
    queries = [
        f"trending {industry} industry news {role} 2025",
        f"latest {industry} business trends executives should know",
        f"AI transformation {industry} sector latest developments",
    ]
    all_results = []
    for query in queries[:2]:  # Limit to 2 queries to conserve API calls
        result = search(query, max_results=3, search_depth="basic")
        if result.get("success"):
            for r in result.get("results", []):
                all_results.append({
                    "title": r["title"],
                    "url": r["url"],
                    "summary": r["content"],
                    "query": query,
                })
    return all_results[:8]


def research_topic(topic: str, context: str = "") -> str:
    """Research a topic to enrich content generation."""
    query = f"{topic} {context} insights statistics research 2025"
    result = search(query, max_results=5, search_depth="advanced")
    if not result.get("success"):
        return ""

    parts = []
    if result.get("answer"):
        parts.append(f"Summary: {result['answer']}")
    for r in result.get("results", [])[:4]:
        parts.append(f"- {r['title']}: {r['content']}")
    return "\n".join(parts)


def _fallback_search(query: str, max_results: int) -> dict:
    """DuckDuckGo Instant Answer API fallback."""
    try:
        resp = requests.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
            timeout=10
        )
        data = resp.json()
        results = []
        for item in data.get("RelatedTopics", [])[:max_results]:
            if isinstance(item, dict) and item.get("Text"):
                results.append({
                    "title": item.get("Text", "")[:80],
                    "url": item.get("FirstURL", ""),
                    "content": item.get("Text", "")[:400],
                    "score": 0.5,
                })
        return {
            "success": True,
            "answer": data.get("AbstractText", ""),
            "results": results,
        }
    except Exception as e:
        return {"success": False, "error": str(e), "results": []}
