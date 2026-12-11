"""
tools.py - Free web tools: search (ddgs) and page reading (trafilatura).
Both functions NEVER raise. On failure they return an empty result, so one
bad website or a rate limit cannot crash the whole research run.
"""
import threading
import time
from urllib.parse import urlparse

import trafilatura
from ddgs import DDGS

MIN_SECONDS_BETWEEN_SEARCHES = 1.5   # DuckDuckGo blocks bursts of searches
MAX_ATTEMPTS = 3

_lock = threading.Lock()
_last_search_time = 0.0


def _throttle() -> None:
    """Make sure searches from parallel researchers are spaced out."""
    global _last_search_time
    with _lock:
        wait = MIN_SECONDS_BETWEEN_SEARCHES - (time.time() - _last_search_time)
        if wait > 0:
            time.sleep(wait)
        _last_search_time = time.time()


def search_web(query: str, max_results: int = 5) -> list[dict]:
    """Search DuckDuckGo with retries. Returns [{'title', 'url', 'snippet'}, ...]."""
    results = []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        _throttle()
        try:
            results = DDGS().text(query, max_results=max_results) or []
            if results:
                break
        except Exception as e:
            print(f"  [search attempt {attempt}/{MAX_ATTEMPTS} failed: {type(e).__name__}]")
        time.sleep(2 * attempt)  # backoff before the next attempt
    return [
        {
            "title": r.get("title", ""),
            "url": r.get("href", ""),
            "snippet": r.get("body", ""),
        }
        for r in results
        if r.get("href", "").startswith("http")
    ]


def fetch_page(url: str, max_chars: int = 3000) -> str:
    """Download a page and return its main text, trimmed. '' on any failure."""
    try:
        downloaded = trafilatura.fetch_url(url)
        if not downloaded:
            return ""
        text = trafilatura.extract(downloaded, include_comments=False, include_tables=False)
        return (text or "")[:max_chars]
    except Exception:
        return ""


# ---------- source quality ranking (a simple heuristic - edit these lists!) ----------
HIGH_AUTHORITY_SUFFIXES = (
    ".gov", ".gov.in", ".nic.in", ".gov.uk", ".edu", ".ac.in", ".ac.uk",
    ".europa.eu", ".who.int", ".un.org", ".worldbank.org", ".imf.org", ".oecd.org",
)
HIGH_AUTHORITY_DOMAINS = (
    "ceew.in", "ieefa.org", "teri.res.in", "iea.org", "irena.org",
    "mdpi.com", "sciencedirect.com", "springer.com", "ieee.org", "downtoearth.org.in",
    "reuters.com", "bbc.com", "economictimes.indiatimes.com", "business-standard.com",
    "livemint.com", "thehindu.com", "indianexpress.com", "deloitte.com", "kpmg.com",
    "pwc.in", "pwc.com", "ey.com", "mckinsey.com", "nature.com", "arxiv.org", "rbi.org.in",
)
LOW_AUTHORITY_DOMAINS = (
    "linkedin.com", "medium.com", "quora.com", "reddit.com", "facebook.com",
    "youtube.com", "pinterest.com", "instagram.com", "x.com", "twitter.com",
)


def source_score(url: str) -> int:
    """2 = high authority, 1 = unknown/neutral, 0 = social or user-generated."""
    host = urlparse(url).netloc.lower().split(":")[0]
    if host.endswith(HIGH_AUTHORITY_SUFFIXES) or any(
        host == d or host.endswith("." + d) for d in HIGH_AUTHORITY_DOMAINS
    ):
        return 2
    if any(host == d or host.endswith("." + d) for d in LOW_AUTHORITY_DOMAINS):
        return 0
    return 1


def rank_results(results: list[dict]) -> list[dict]:
    """Reorder search results, best sources first. Never removes anything.
    Python's sort is stable, so equal scores keep the search engine's order."""
    return sorted(results, key=lambda r: source_score(r["url"]), reverse=True)