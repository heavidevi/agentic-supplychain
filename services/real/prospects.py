"""Optional read-only public prospect lookup. Does NOT contact anyone."""
import asyncio
import os
import time
from urllib.parse import urlparse

import httpx

_cache = None
_lock = asyncio.Lock()


async def prospects():
    global _cache
    key = os.getenv("TAVILY_API_KEY")
    if not key:
        return {"status": "not_configured", "prospects": []}
    async with _lock:
        if _cache and time.monotonic() - _cache[0] < 3600:
            return _cache[1]
        try:
            async with httpx.AsyncClient(timeout=10) as c:
                r = await c.post("https://api.tavily.com/search",
                    headers={"Authorization": f"Bearer {key}"},
                    json={"query": "Pakistan cotton yarn spinning mills official company websites", "max_results": 8})
                r.raise_for_status()
                raw = r.json()["results"]
            results = []
            for item in raw:
                link = item.get("url", "")
                if urlparse(link).scheme == "https":
                    results.append({"title": str(item.get("title", ""))[:180], "url": link})
            result = {"status": "public_search_results_unverified", "prospects": results}
            _cache = (time.monotonic(), result)
            return result
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            return {"status": "unavailable", "prospects": []}
