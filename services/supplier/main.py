"""Supplier agent = Nishat Mills (port 8002). Owner: Dev3.
Rule-based negotiation (never fails in demo). Wrap/replace with CrewAI later if time: keep handle() contract.
A2A messages IN : rfq | offer | confirm        (see docs/CONTRACTS.md)
A2A messages OUT: quote | counter | accept | confirmed | reject
"""
import uuid

from fastapi import FastAPI

from shared.a2a import add_a2a_routes, make_card
from shared.config import url
from shared.events import emit
from services.real.llm import seller_counter
from shared.mcp import call_tool

app = FastAPI(title="supplier-agent")
SESSIONS: dict = {}
ME = "supplier"

card = make_card("Nishat Mills Supplier Agent", "Sells combed cotton yarn; negotiates price & delivery.",
                 url("supplier"), ["quote_yarn", "negotiate_price", "confirm_po"])


async def _say(kind, text, data):
    await emit("a2a", ME, "buyer", text, {"type": kind, **data})


async def handle(d: dict) -> dict:
    t = d.get("type")

    if t == "rfq":
        qty = d["qty_kg"]
        stock = (await call_tool("nishat_mcp", "get_stock", caller=ME))["stock_kg"]
        if stock < qty:
            out = {"type": "reject", "reason": "insufficient stock"}
            await _say("reject", "Sorry, not enough stock.", out)
            return out
        pr = await call_tool("nishat_mcp", "get_pricing", caller=ME)  # private, stays here
        sid = uuid.uuid4().hex[:8]
        SESSIONS[sid] = {"ask": pr["list_price"], "min": pr["min_price"], "qty": qty}
        out = {"type": "quote", "session": sid, "price": pr["list_price"], "qty_kg": qty, "round": 0}
        await _say("quote", f"Quote for {qty} kg combed cotton yarn: PKR{pr['list_price']}/kg (list price).", out)
        return out

    s = SESSIONS.get(d.get("session"))
    if not s:
        return {"type": "reject", "reason": "unknown session"}

    if t == "offer":
        bid, rnd = d["price"], d.get("round", 1)
        if bid >= max(s["min"], s["ask"] * 0.97):
            out = {"type": "accept", "session": d["session"], "price": bid, "round": rnd}
            await _say("accept", f"Your offer PKR{bid}/kg works for us. Please confirm the PO.", out)
            return out
        decision = await seller_counter(bid, s["ask"], s["min"], 0.5, rnd)
        s["ask"] = decision.price
        msg = f"We can counter at PKR{s['ask']}/kg. {decision.reason}"
        out = {"type": "counter", "session": d["session"], "price": s["ask"], "round": rnd,
               "message": msg, **decision.event_fields()}
        await _say("counter", msg, out)
        return out

    if t == "confirm":
        if d["price"] < s["min"]:
            return {"type": "reject", "reason": "below minimum"}
        stock = await call_tool("nishat_mcp", "reserve_stock", {"kg": s["qty"]}, caller=ME)
        po = "PO-NM-" + uuid.uuid4().hex[:6].upper()
        out = {"type": "confirmed", "po_id": po, "price": d["price"], "qty_kg": s["qty"]}
        await _say("confirmed", f"PO {po} confirmed at PKR{d['price']}/kg. Stock reserved.", out)
        return out

    return {"type": "reject", "reason": f"unknown type {t}"}


add_a2a_routes(app, card, handle)
