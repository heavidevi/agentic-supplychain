"""Gateway / orchestrator + event bus + static dashboard (port 8000). Owner: Dev4.
  POST /events            agents push events here
  GET  /api/events?since  dashboard polls
  POST /api/run           reset + start the scenario
  GET  /api/status        health of all services
  GET  /api/private       judge-only view of Interloop private data
  GET  /api/audit         did any secret leak onto the event bus?
"""
import asyncio
import json
import time

import httpx
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from shared.a2a import send
from shared.config import PORTS, ROOT, url
from shared.mcp import call_tool

app = FastAPI(title="gateway")
EVENTS: list = []
STATE = {"run": 0, "running": False}


@app.post("/events")
async def add_event(request: Request):
    e = await request.json()
    e["id"] = len(EVENTS) + 1
    e["ts"] = time.time()
    EVENTS.append(e)
    return {"ok": True}


@app.get("/api/events")
async def get_events(since: int = 0):
    return {"run": STATE["run"], "running": STATE["running"], "events": [e for e in EVENTS if e["id"] > since]}


async def _scenario():
    STATE["running"] = True
    try:
        await send(url("buyer"), {"type": "start_order"}, timeout=300)
    except Exception as e:  # noqa
        EVENTS.append({"id": len(EVENTS) + 1, "ts": time.time(), "kind": "error", "source": "gateway",
                       "target": "", "text": f"Scenario crashed: {e}", "data": {}})
    finally:
        STATE["running"] = False


@app.post("/api/run")
async def run():
    if STATE["running"]:
        return {"ok": False, "reason": "already running"}
    EVENTS.clear()
    STATE["run"] += 1
    for srv in ("interloop_mcp", "nishat_mcp"):
        try:
            await call_tool(srv, "reset", quiet=True)
        except Exception:
            pass
    asyncio.create_task(_scenario())
    return {"ok": True, "run": STATE["run"]}


async def _ping(name):
    path = "/health" if name.endswith("mcp") else "/.well-known/agent.json"
    if name == "gateway":
        return name, True
    try:
        async with httpx.AsyncClient(timeout=1.5) as c:
            return name, (await c.get(url(name) + path)).status_code == 200
    except Exception:
        return name, False


@app.get("/api/status")
async def status():
    return dict(await asyncio.gather(*[_ping(n) for n in PORTS]))


@app.get("/api/private")
async def private():
    try:
        return {"inventory": await call_tool("interloop_mcp", "get_inventory", quiet=True),
                "order": await call_tool("interloop_mcp", "get_order", quiet=True),
                "budget": await call_tool("interloop_mcp", "get_budget", quiet=True)}
    except Exception as e:  # noqa
        return {"error": str(e)}


@app.get("/api/audit")
async def audit():
    """Leak check: Nishat's secret floor must never appear in any event."""
    try:
        pr = await call_tool("nishat_mcp", "get_pricing", quiet=True)
    except Exception:
        return {"checked": False}
    blob = json.dumps(EVENTS)
    secrets = [str(pr["cost_floor"]), str(pr["min_price"])]
    return {"checked": True, "events_scanned": len(EVENTS), "leaked": any(f'"{s}' in blob or f': {s}' in blob for s in secrets)}


app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
