"""Fire-and-forget event bus -> gateway. Powers the dashboard. Owner: Dev4."""
import httpx
from .config import url


async def emit(kind: str, source: str, target: str = "", text: str = "", data: dict | None = None):
    """kind: info | a2a | mcp | result | error"""
    try:
        async with httpx.AsyncClient(timeout=3) as c:
            await c.post(url("gateway") + "/events", json={
                "kind": kind, "source": source, "target": target,
                "text": text, "data": data or {},
            })
    except Exception:
        pass  # dashboard being down must never break agents
