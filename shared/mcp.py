"""Tiny MCP-style tool server + client (JSON-RPC: initialize, tools/list, tools/call)
over HTTP at POST /mcp. Zero heavy deps so it always runs. Owner: Dev4 (Dev1 uses it).
To swap to the official `mcp` SDK later, keep the same tool functions.
"""
import json
import uuid

import httpx
from fastapi import FastAPI, Request

from .config import url
from .events import emit


def create_mcp_app(name: str, tools: dict) -> FastAPI:
    """tools = {"tool_name": (python_function, "description")}"""
    app = FastAPI(title=name)

    @app.get("/health")
    async def health():
        return {"ok": True, "server": name}

    @app.post("/mcp")
    async def rpc(request: Request):
        body = await request.json()
        method, rid = body.get("method"), body.get("id")
        try:
            if method == "initialize":
                result = {"protocolVersion": "2025-03-26", "capabilities": {"tools": {}},
                          "serverInfo": {"name": name, "version": "1.0.0"}}
            elif method == "tools/list":
                result = {"tools": [{"name": n, "description": d, "inputSchema": {"type": "object"}}
                                    for n, (_, d) in tools.items()]}
            elif method == "tools/call":
                p = body["params"]
                out = tools[p["name"]][0](**(p.get("arguments") or {}))
                result = {"content": [{"type": "text", "text": json.dumps(out)}],
                          "structuredContent": out}
            else:
                return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "method not found"}}
        except Exception as e:  # noqa
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": str(e)}}
        return {"jsonrpc": "2.0", "id": rid, "result": result}

    return app


async def call_tool(server: str, tool: str, args: dict | None = None, caller: str = "", quiet: bool = False):
    """server: 'interloop_mcp' | 'nishat_mcp'. Result values are NOT put on the event bus (privacy)."""
    payload = {"jsonrpc": "2.0", "id": uuid.uuid4().hex, "method": "tools/call",
               "params": {"name": tool, "arguments": args or {}}}
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.post(url(server) + "/mcp", json=payload)
        r.raise_for_status()
        j = r.json()
    if "error" in j:
        raise RuntimeError(j["error"]["message"])
    if not quiet:
        await emit("mcp", caller, server, f"MCP tool call: {tool}()", {"tool": tool})
    return j["result"]["structuredContent"]
