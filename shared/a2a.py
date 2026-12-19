"""Minimal A2A (Agent2Agent) layer: Agent Card + JSON-RPC `message/send`. Owner: Dev4.

Every agent calls `add_a2a_routes(app, card, handler)` and gets:
  GET  /.well-known/agent.json   (Agent Card, discovery)
  POST /a2a                      (JSON-RPC 2.0, method message/send)
`handler(data: dict) -> dict` is the only thing an agent author writes.
"""
import inspect
import uuid

import httpx
from fastapi import Request


def make_card(name, description, url, skills):
    return {
        "name": name, "description": description, "url": url, "version": "1.0.0",
        "protocolVersion": "0.3.0",
        "capabilities": {"streaming": False},
        "defaultInputModes": ["application/json"],
        "defaultOutputModes": ["application/json"],
        "skills": [{"id": s, "name": s, "description": s, "tags": []} for s in skills],
    }


def _message(data, role):
    return {"kind": "message", "role": role, "messageId": uuid.uuid4().hex,
            "parts": [{"kind": "data", "data": data}]}


def add_a2a_routes(app, card, handler):
    async def card_route():
        return card

    app.add_api_route("/.well-known/agent.json", card_route, methods=["GET"])
    app.add_api_route("/.well-known/agent-card.json", card_route, methods=["GET"])

    async def rpc(request: Request):
        body = await request.json()
        try:
            data = body["params"]["message"]["parts"][0]["data"]
            out = handler(data)
            if inspect.isawaitable(out):
                out = await out
        except Exception as e:  # noqa
            return {"jsonrpc": "2.0", "id": body.get("id"),
                    "error": {"code": -32000, "message": f"{type(e).__name__}: {e}"}}
        return {"jsonrpc": "2.0", "id": body.get("id"), "result": _message(out, "agent")}

    app.add_api_route("/a2a", rpc, methods=["POST"])


async def send(base_url: str, data: dict, timeout: float = 180) -> dict:
    """Send an A2A message to another agent, get its data reply."""
    payload = {"jsonrpc": "2.0", "id": uuid.uuid4().hex, "method": "message/send",
               "params": {"message": _message(data, "user")}}
    async with httpx.AsyncClient(timeout=timeout) as c:
        r = await c.post(base_url.rstrip("/") + "/a2a", json=payload)
        r.raise_for_status()
        j = r.json()
    if "error" in j:
        raise RuntimeError(j["error"]["message"])
    return j["result"]["parts"][0]["data"]


async def fetch_card(base_url: str) -> dict:
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(base_url.rstrip("/") + "/.well-known/agent.json")
        r.raise_for_status()
        return r.json()
