"""Firecrawl — LLM-ready website scraping for brand intelligence."""
import requests
from config import config


def scrape_website(url: str, include_subpages: bool = True) -> dict:
    """
    Scrape a website using Firecrawl and return clean markdown content.
    Falls back to requests-based scraping if Firecrawl key is not set or fails.
    """
    if config.FIRECRAWL_API_KEY:
        result = _scrape_firecrawl(url)
        # If Firecrawl succeeded with content, return it
        if result.get("success") and result.get("content"):
            return result
        # Otherwise fall through to fallback
    return _scrape_fallback(url)


def _scrape_firecrawl(url: str) -> dict:
    """Use Firecrawl API v1 — scrape_url only (synchronous, reliable)."""
    try:
        # Use REST API directly to avoid SDK version issues
        headers = {
            "Authorization": f"Bearer {config.FIRECRAWL_API_KEY}",
            "Content-Type": "application/json",
        }
        payload = {
            "url": url,
            "formats": ["markdown"],
            "onlyMainContent": True,
            "timeout": 20000,
        }
        resp = requests.post(
            "https://api.firecrawl.dev/v1/scrape",
            json=payload,
            headers=headers,
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()

        if not data.get("success"):
            return {"success": False, "error": data.get("error", "Firecrawl returned failure"), "content": ""}

        doc = data.get("data", {})
        content = doc.get("markdown", "") or doc.get("content", "")
        meta = doc.get("metadata", {})

        if not content:
            return {"success": False, "error": "No content returned from Firecrawl", "content": ""}

        return {
            "success": True,
            "content": content[:10000],
            "title": meta.get("title", ""),
            "description": meta.get("description", ""),
            "url": url,
            "pages_scraped": 1,
        }
    except requests.exceptions.Timeout:
        return {"success": False, "error": "Firecrawl request timed out", "content": ""}
    except Exception as e:
        return {"success": False, "error": str(e), "content": ""}


def _scrape_fallback(url: str) -> dict:
    """Fallback scraper using requests + basic HTML parsing."""
    try:
        import re
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        resp = requests.get(url, headers=headers, timeout=20, allow_redirects=True)
        resp.raise_for_status()
        html = resp.text

        # Remove scripts, styles, nav, footer
        html = re.sub(r'<script[^>]*>[\s\S]*?</script>', '', html, flags=re.IGNORECASE)
        html = re.sub(r'<style[^>]*>[\s\S]*?</style>', '', html, flags=re.IGNORECASE)
        html = re.sub(r'<nav[^>]*>[\s\S]*?</nav>', '', html, flags=re.IGNORECASE)
        html = re.sub(r'<footer[^>]*>[\s\S]*?</footer>', '', html, flags=re.IGNORECASE)
        html = re.sub(r'<header[^>]*>[\s\S]*?</header>', '', html, flags=re.IGNORECASE)

        # Extract text
        text = re.sub(r'<[^>]+>', ' ', html)
        text = re.sub(r'&nbsp;', ' ', text)
        text = re.sub(r'&amp;', '&', text)
        text = re.sub(r'&lt;', '<', text)
        text = re.sub(r'&gt;', '>', text)
        text = re.sub(r'\s+', ' ', text).strip()

        if len(text) < 100:
            return {"success": False, "error": "Could not extract meaningful content from this page.", "content": ""}

        # Get title
        title_match = re.search(r'<title>(.*?)</title>', resp.text, re.IGNORECASE)
        title = title_match.group(1).strip() if title_match else ""

        # Get meta description
        desc_match = re.search(
            r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
            resp.text, re.IGNORECASE
        )
        description = desc_match.group(1).strip() if desc_match else ""

        return {
            "success": True,
            "content": text[:10000],
            "title": title,
            "description": description,
            "url": url,
            "pages_scraped": 1,
        }
    except requests.exceptions.SSLError:
        # Try without SSL verification
        try:
            import re
            headers = {"User-Agent": "Mozilla/5.0 (compatible; SuiteContentBot/1.0)"}
            resp = requests.get(url, headers=headers, timeout=20, verify=False)
            html = resp.text
            text = re.sub(r'<[^>]+>', ' ', html)
            text = re.sub(r'\s+', ' ', text).strip()
            return {"success": True, "content": text[:10000], "title": "", "description": "", "url": url, "pages_scraped": 1}
        except Exception as e2:
            return {"success": False, "error": str(e2), "content": ""}
    except Exception as e:
        return {"success": False, "error": str(e), "content": ""}
