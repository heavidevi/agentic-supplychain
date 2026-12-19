"""Buyer agent = Interloop procurement (port 8001). Owner: Dev2.
Orchestrates the whole story. Pure async functions so you can port each step into a LangGraph node.
Flow: MCP(check shortage + secret budget) -> discover supplier (Agent Card) -> RFQ -> offer/counter loop
      -> confirm PO -> book logistics -> emit result.
"""
import asyncio
import math

from fastapi import FastAPI

from shared.a2a import add_a2a_routes, fetch_card, make_card, send
from shared.config import MAX_ROUNDS, STEP_DELAY, url
from shared.events import emit
from shared.llm import say
from shared.mcp import call_tool

app = FastAPI(title="buyer-agent")
ME = "buyer"
card = make_card("Interloop Buyer Agent", "Procures yarn for Interloop within a private budget.",
                 url("buyer"), ["procure_yarn", "start_order"])


async def pause():
    await asyncio.sleep(STEP_DELAY)


async def a2a(target, base, data, text):
    await emit("a2a", ME, target, text, data)
    await pause()
    reply = await send(base, data)
    await pause()
    return reply


async def run_order() -> dict:
    # 1. Private data via MCP (never leaves Interloop)
    order = await call_tool("interloop_mcp", "get_order", caller=ME)
    inv = await call_tool("interloop_mcp", "get_inventory", caller=ME)
    budget = (await call_tool("interloop_mcp", "get_budget", caller=ME))["max_price_usd_per_kg"]
    need = order["qty_pairs"] * order["yarn_per_pair_kg"]
    have = inv["combed_cotton_yarn_kg"]
    short = need - have
    await emit("info", ME, "", f"Rush order: {order['qty_pairs']:,} pairs for {order['destination']}. "
                               f"Need {need:,.0f} kg yarn, have {have:,.0f} kg -> short {short:,.0f} kg "
                               f"({short / need:.0%}). Searching suppliers.", {"step": "shortage"})
    await pause()
    if short <= 0:
        res = {"status": "no_purchase_needed"}
        await emit("result", ME, "", "No purchase needed.", res)
        return res
    qty = math.ceil(short * 1.05)  # 5% safety buffer

    # 2. Discovery via A2A Agent Card
    sup_url, log_url = url("supplier"), url("logistics")
    sc = await fetch_card(sup_url)
    await emit("a2a", ME, "supplier", f"Discovered agent via Agent Card: '{sc['name']}' skills={[s['id'] for s in sc['skills']]}",
               {"type": "discovery", "step": "discovery"})
    await pause()

    # 3. RFQ + negotiation
    q = await a2a("supplier", sup_url, {"type": "rfq", "qty_kg": qty, "product": "combed_cotton_yarn"},
                  f"RFQ: need {qty} kg combed cotton yarn. Please quote.")
    if q["type"] != "quote":
        res = {"status": "failed", "reason": q.get("reason")}
        await emit("error", ME, "", f"Supplier rejected RFQ: {q.get('reason')}", res)
        return res
    sid, list_price, ask = q["session"], q["price"], q["price"]
    bid = round(budget * 0.76, 2)
    agreed = None
    for rnd in range(1, MAX_ROUNDS + 1):
        msg = await say(f"Offer ${bid}/kg for {qty} kg yarn, mention long-term relationship.",
                        f"Our offer is ${bid}/kg for {qty} kg. We are a repeat export customer.")
        reply = await a2a("supplier", sup_url,
                          {"type": "offer", "session": sid, "price": bid, "round": rnd, "message": msg}, msg)
        if reply["type"] == "accept":
            agreed = bid
            break
        ask = reply["price"]
        if ask <= budget and (ask <= bid * 1.04 or rnd == MAX_ROUNDS):
            agreed = ask
            break
        bid = round(min(budget, bid + (ask - bid) * 0.5), 2)
    if agreed is None:
        res = {"status": "failed", "reason": "no agreement within budget"}
        await emit("error", ME, "", "No deal within budget. Walking away.", res)
        return res

    # 4. Confirm PO
    po = await a2a("supplier", sup_url, {"type": "confirm", "session": sid, "price": agreed},
                   f"Deal at ${agreed}/kg. Confirming purchase order.")
    if po["type"] != "confirmed":
        res = {"status": "failed", "reason": po.get("reason")}
        await emit("error", ME, "", f"PO failed: {po.get('reason')}", res)
        return res

    # 5. Logistics
    ship = await a2a("logistics", log_url,
                     {"type": "book", "qty_kg": qty, "origin": "Nishat Mills, Lahore", "destination": "Interloop, Faisalabad"},
                     f"Booking container + Karachi port slot for {qty} kg.")

    res = {
        "status": "success", "po_id": po["po_id"], "qty_kg": qty, "agreed_price": agreed, "list_price": list_price,
        "total_usd": round(agreed * qty, 2), "savings_vs_list_usd": round((list_price - agreed) * qty, 2),
        "tracking_id": ship["tracking_id"], "eta_days": ship["eta_days"], "legs": ship["legs"], "note": ship["note"],
    }
    await emit("result", ME, "", f"Contract signed: {qty} kg @ ${agreed}/kg. Savings vs list: ${res['savings_vs_list_usd']:,.0f}.", res)
    return res


async def handle(d: dict) -> dict:
    if d.get("type") == "start_order":
        return await run_order()
    return {"type": "reject", "reason": "unknown type"}


add_a2a_routes(app, card, handle)
