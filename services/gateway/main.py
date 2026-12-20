"""Gateway / orchestrator + event bus + static dashboard (port 8000). Owner: Dev4.
  POST /events            agents push events here
  GET  /api/events?since  dashboard polls
  POST /api/run           reset + start the scenario
  GET  /api/status        health of all services
  GET  /api/private       judge-only view of Interloop private data
  GET  /api/audit         did any secret leak onto the event bus?
"""
import asyncio
from contextlib import asynccontextmanager
import json
import os
import tempfile
import threading
import time

import httpx
from fastapi import Body, FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from shared.a2a import send
from shared.config import DATA_DIR, PORTS, ROOT, url
from shared.mcp import call_tool
from services.real.gateway import router as real_router

EVENTS_FILE = DATA_DIR / "events.json"
EVENTS_LOCK = threading.Lock()


def _load_events() -> list:
    """Load persisted events from disk; return empty list if missing or corrupt."""
    try:
        with EVENTS_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    if not all(
        isinstance(item, dict) and isinstance(item.get("id"), int) and not isinstance(item.get("id"), bool)
        for item in data
    ):
        return []
    return data


def _save_events_locked() -> None:
    """Atomically write EVENTS to EVENTS_FILE; caller must hold EVENTS_LOCK."""
    EVENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=EVENTS_FILE.parent, prefix=".events_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(EVENTS, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, EVENTS_FILE)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def _append_event(event: dict) -> None:
    """Assign id/ts, append event to memory, and persist atomically under lock."""
    with EVENTS_LOCK:
        event["id"] = max((ev.get("id", 0) for ev in EVENTS), default=0) + 1
        event["ts"] = time.time()
        EVENTS.append(event)
        _save_events_locked()


EVENTS: list = _load_events()
STATE = {"run": 0, "running": False}
MARKET_ORDERS: list[dict] = []
MARKET_QUEUE: list[dict] = []
ACTIVE_MARKET_RUN: dict | None = None
MARKET_WORKER: asyncio.Task | None = None
MARKET_RUN_START_IDS: dict[int, int] = {}


@asynccontextmanager
async def lifespan(application: FastAPI):
    with EVENTS_LOCK:
        EVENTS[:] = _load_events()
    application.state.http = httpx.AsyncClient(timeout=1.5)
    try:
        yield
    finally:
        await application.state.http.aclose()
        application.state.http = None


app = FastAPI(title="gateway", lifespan=lifespan)
app.include_router(real_router)


@app.post("/events")
async def add_event(request: Request):
    e = await request.json()
    data = e.get("data") or {}
    if ACTIVE_MARKET_RUN is not None and (data.get("run_id") is None or data.get("run_id") == ACTIVE_MARKET_RUN["run"]):
        e["run_id"] = e.get("run_id") or data.get("run_id") or ACTIVE_MARKET_RUN["run"]
        if e["run_id"] == ACTIVE_MARKET_RUN["run"]:
            if data.get("phase") == "order":
                ACTIVE_MARKET_RUN["requested_kg"] = data.get("total_kg", ACTIVE_MARKET_RUN["requested_kg"])
                ACTIVE_MARKET_RUN["secured_kg"] = data.get("own_kg", 0)
                ACTIVE_MARKET_RUN["remaining_kg"] = data.get("need_kg", ACTIVE_MARKET_RUN["requested_kg"])
            elif data.get("phase") == "lot_done":
                ACTIVE_MARKET_RUN["secured_kg"] += data.get("qty_kg", 0)
                ACTIVE_MARKET_RUN["remaining_kg"] = max(0, ACTIVE_MARKET_RUN["requested_kg"] - ACTIVE_MARKET_RUN["secured_kg"])
            elif e.get("kind") == "result":
                ACTIVE_MARKET_RUN["secured_kg"] = data.get("own_kg", 0) + data.get("purchased_kg", 0)
                ACTIVE_MARKET_RUN["remaining_kg"] = data.get("unfilled_kg", 0)
                ACTIVE_MARKET_RUN["status"] = "completed" if data.get("status") in ("success", "partial") and ACTIVE_MARKET_RUN["secured_kg"] > 0 else "rejected"
            elif e.get("kind") == "error":
                ACTIVE_MARKET_RUN["status"] = "rejected"
    _append_event(e)
    return {"ok": True}


@app.get("/api/events")
async def get_events(since: int = 0):
    with EVENTS_LOCK:
        if ACTIVE_MARKET_RUN is not None:
            run_id = ACTIVE_MARKET_RUN["run"]
            start_id = MARKET_RUN_START_IDS.get(run_id, 0)
            events = [event for event in EVENTS if event["id"] > max(since, start_id) and event.get("run_id") == run_id]
        else:
            events = [event for event in EVENTS if event["id"] > since]
    return {"run": ACTIVE_MARKET_RUN["run"] if ACTIVE_MARKET_RUN is not None else STATE["run"], "running": STATE["running"], "events": events}


@app.get("/api/market/orders")
async def market_orders():
    public_fields = ("run", "status", "requested_kg", "secured_kg", "remaining_kg")
    return {"orders": [{key: order.get(key) for key in public_fields} for order in MARKET_ORDERS]}


async def _run_market_queue():
    global ACTIVE_MARKET_RUN
    while MARKET_QUEUE:
        order = MARKET_QUEUE.pop(0)
        ACTIVE_MARKET_RUN = order
        order["status"] = "pending"
        with EVENTS_LOCK:
            MARKET_RUN_START_IDS[order["run"]] = max((event.get("id", 0) for event in EVENTS), default=0)
        try:
            response = await send(url("market"), {"type": "big_order", **order["request"]}, timeout=900)
            if isinstance(response, dict) and response.get("status") in ("success", "partial"):
                order["status"] = "completed" if response.get("own_kg", 0) + response.get("purchased_kg", 0) > 0 else "rejected"
                order["secured_kg"] = response.get("own_kg", 0) + response.get("purchased_kg", 0)
                order["remaining_kg"] = response.get("unfilled_kg", 0)
            elif order["status"] == "pending":
                order["status"] = "rejected"
        except Exception as e:  # noqa
            order["status"] = "rejected"
            _append_event({"kind": "error", "source": "gateway", "target": "",
                           "text": f"Market run crashed: {e}", "data": {}, "run_id": order["run"]})
        finally:
            ACTIVE_MARKET_RUN = None
    STATE["running"] = False


class RunRequest(BaseModel):
    budget: float | None = Field(default=None, gt=0, allow_inf_nan=False)


async def _scenario(budget: float | None = None):
    STATE["running"] = True
    try:
        payload = {"type": "start_order"} if budget is None else {"type": "start_order", "budget": budget}
        await send(url("buyer"), payload, timeout=300)
    except Exception as e:  # noqa
        _append_event({"kind": "error", "source": "gateway",
                       "target": "", "text": f"Scenario crashed: {e}", "data": {}})
    finally:
        STATE["running"] = False


@app.post("/api/run")
async def run(body: RunRequest | None = Body(default=None)):
    if STATE["running"]:
        return {"ok": False, "reason": "already running"}
    budget = body.budget if body is not None else None
    with EVENTS_LOCK:
        if not MARKET_QUEUE and ACTIVE_MARKET_RUN is None:
            EVENTS.clear()
            _save_events_locked()
    STATE["run"] = max(STATE["run"], max((order["run"] for order in MARKET_ORDERS), default=0)) + 1
    for srv in ("interloop_mcp", "nishat_mcp"):
        try:
            await call_tool(srv, "reset", quiet=True)
        except Exception:
            pass
    asyncio.create_task(_scenario(budget))
    return {"ok": True, "run": STATE["run"]}


async def _ping(name: str, client: httpx.AsyncClient | None = None):
    path = "/health" if name.endswith("mcp") else "/.well-known/agent.json"
    if name == "gateway":
        return name, True
    try:
        if client is not None:
            return name, (await client.get(url(name) + path)).status_code == 200
        async with httpx.AsyncClient(timeout=1.5) as c:
            return name, (await c.get(url(name) + path)).status_code == 200
    except Exception:
        return name, False


@app.get("/api/status")
async def status():
    client = getattr(app.state, "http", None)
    return dict(await asyncio.gather(*[_ping(n, client) for n in PORTS]))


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
    with EVENTS_LOCK:
        blob = json.dumps(EVENTS)
        events_scanned = len(EVENTS)
    secrets = [str(pr["cost_floor"]), str(pr["min_price"])]
    return {"checked": True, "events_scanned": events_scanned, "leaked": any(f'"{s}' in blob or f': {s}' in blob for s in secrets)}


@app.post("/api/market/run")
async def market_run(request: Request):
    global MARKET_WORKER
    if STATE["running"] and not MARKET_QUEUE and ACTIVE_MARKET_RUN is None:
        return {"ok": False, "reason": "another scenario is already running"}
    try:
        body = await request.json()
        if not isinstance(body, dict):
            body = {}
    except Exception:
        body = {}
    if not MARKET_QUEUE and ACTIVE_MARKET_RUN is None:
        with EVENTS_LOCK:
            EVENTS.clear()
            _save_events_locked()
    STATE["run"] = max(STATE["run"], max((order["run"] for order in MARKET_ORDERS), default=0)) + 1
    order = {
        "run": STATE["run"], "status": "pending", "requested_kg": body.get("qty_kg", 46000),
        "secured_kg": 0, "remaining_kg": body.get("qty_kg", 46000), "request": body,
    }
    body["_gateway_run"] = order["run"]
    MARKET_ORDERS.append(order)
    MARKET_QUEUE.append(order)
    STATE["running"] = True
    if MARKET_WORKER is None or MARKET_WORKER.done():
        MARKET_WORKER = asyncio.create_task(_run_market_queue())
    return {"ok": True, "run": STATE["run"]}


@app.get("/", include_in_schema=False)
async def home():
    return FileResponse(ROOT / "frontend" / "saude-baazi.html")


app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
