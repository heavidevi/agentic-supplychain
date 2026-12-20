"""Buyer agent = Interloop procurement (port 8001). Owner: Dev2.
Orchestrates the whole story as a LangGraph: check -> discover -> negotiate -> confirm -> book.
Without LangGraph installed (or BUYER_ENGINE=plain) the same nodes run in sequence.
Flow: MCP(check shortage + secret budget) -> discover supplier (Agent Card) -> RFQ -> offer/counter loop
      -> confirm PO -> book logistics -> emit result.
"""
import asyncio
import math
import os
from typing import TypedDict

from fastapi import FastAPI

from shared.a2a import add_a2a_routes, fetch_card, make_card, send
from shared.config import MAX_ROUNDS, STEP_DELAY, url
from shared.events import emit
from shared.mcp import call_tool
from services.real.llm import buyer_bid

from .strategy import Strategy, negotiate

try:  # optional: plain sequential runner is used if LangGraph is not installed
    from langgraph.graph import END, StateGraph
except ImportError:  # pragma: no cover
    END = StateGraph = None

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


class BuyerFailure(Exception):
    """Raised by any node to stop the flow; run_order() turns it into ONE clean error event.
    Never put the budget in text/extra."""

    def __init__(self, stage: str, text: str, reason: str, **extra):
        super().__init__(text)
        self.stage, self.text, self.reason, self.extra = stage, text, reason, extra


async def fail(stage: str, text: str, reason: str, **extra) -> dict:
    res = {"status": "failed", "stage": stage, "reason": reason, **extra}
    await emit("error", ME, "", text, res)
    return res


class S(TypedDict, total=False):
    """Graph state. Lives only inside the buyer process (budget never leaves it)."""
    order: dict
    budget: float
    qty: int
    sid: str
    list_price: float
    agreed: float
    po: dict
    result: dict  # final result; set by check (nothing to buy) or book (success)


async def check_node(s: S) -> S:
    """1. Private data via MCP (never leaves Interloop)."""
    order = await call_tool("interloop_mcp", "get_order", caller=ME)
    inv = await call_tool("interloop_mcp", "get_inventory", caller=ME)
    budget = (await call_tool("interloop_mcp", "get_budget", caller=ME))["max_price_PKR_per_kg"]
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
        return {"result": res}
    return {"order": order, "budget": budget, "qty": math.ceil(short * 1.05)}  # 5% safety buffer


async def discover_node(s: S) -> S:
    """2. Discovery via A2A Agent Card."""
    try:
        sc = await fetch_card(url("supplier"))
    except Exception as e:  # noqa
        raise BuyerFailure("discovery", f"Supplier agent not reachable for discovery: {type(e).__name__}",
                           str(e) or type(e).__name__)
    await emit("a2a", ME, "supplier", f"Discovered agent via Agent Card: '{sc['name']}' skills={[x['id'] for x in sc['skills']]}",
               {"type": "discovery", "step": "discovery"})
    await pause()
    return {}


async def negotiate_node(s: S) -> S:
    """3. RFQ, then urgency-based offer/counter loop (rules live in strategy.py)."""
    qty, sup_url = s["qty"], url("supplier")
    q = await a2a("supplier", sup_url, {"type": "rfq", "qty_kg": qty, "product": "combed_cotton_yarn"},
                  f"RFQ: need {qty} kg combed cotton yarn. Please quote.")
    if q.get("type") != "quote":
        raise BuyerFailure("rfq", f"Supplier rejected RFQ: {q.get('reason', 'no reason given')}", q.get("reason") or "rfq rejected")
    sid = q["session"]

    deadline = s["order"].get("deadline_days")
    strat = Strategy.for_order(s["budget"], deadline, MAX_ROUNDS)
    await emit("info", ME, "", f"Deadline {deadline if deadline is not None else 'unknown'} days -> urgency {strat.urgency:.0%}. "
                               f"{'Conceding faster to secure supply.' if strat.urgency >= 0.5 else 'Negotiating patiently.'}",
               {"deadline_days": deadline, "urgency": round(strat.urgency, 2)})

    decision_fields = {"used_llm": False, "reason": "Rule-based opening bid."}

    async def next_bid(bid, ask, rnd):
        decision = await buyer_bid(qty, bid, ask, rnd, MAX_ROUNDS, strat.ceiling,
                                   fallback_price=strat.next_bid(bid, ask, rnd))
        decision_fields.update(decision.event_fields())
        return decision.price

    async def send_offer(bid: float, rnd: int) -> dict:
        msg = f"Our offer is PKR{bid}/kg for {qty} kg. {decision_fields['reason']}"
        return await a2a("supplier", sup_url, {"type": "offer", "session": sid, "price": bid, "round": rnd,
                         "message": msg, **decision_fields}, msg)

    out = await negotiate(strat, q["price"], send_offer, next_bid)
    if out.rejected is not None:
        why = out.rejected.get("reason")
        raise BuyerFailure("negotiation", f"Supplier ended negotiation in round {out.rounds}: {why or out.rejected.get('type')}",
                           why or "unexpected reply", rounds=out.rounds)
    if out.agreed is None:
        raise BuyerFailure("negotiation", f"No deal within budget after {out.rounds} rounds "
                                          f"(supplier's last ask PKR{out.last_ask}/kg). Walking away.",
                           "no agreement within budget", rounds=out.rounds)
    return {"sid": sid, "list_price": q["price"], "agreed": out.agreed}


async def confirm_node(s: S) -> S:
    """4. Confirm PO."""
    agreed = s["agreed"]
    po = await a2a("supplier", url("supplier"), {"type": "confirm", "session": s["sid"], "price": agreed},
                   f"Deal at PKR{agreed}/kg. Confirming purchase order.")
    if po.get("type") != "confirmed":
        raise BuyerFailure("confirm", f"PO failed: {po.get('reason', 'no reason given')}",
                           po.get("reason") or "po not confirmed", agreed_price=agreed)
    return {"po": po}


async def book_node(s: S) -> S:
    """5. Logistics + final result."""
    qty, agreed, po, list_price = s["qty"], s["agreed"], s["po"], s["list_price"]
    try:
        ship = await a2a("logistics", url("logistics"),
                         {"type": "book", "qty_kg": qty, "origin": "Nishat Mills, Lahore", "destination": "Interloop, Faisalabad"},
                         f"Booking container + Karachi port slot for {qty} kg.")
    except Exception as e:  # noqa
        ship = {"type": "reject", "reason": f"logistics unreachable ({type(e).__name__})"}
    if ship.get("type") != "booked":
        raise BuyerFailure("logistics", f"PO {po['po_id']} confirmed but logistics booking failed: "
                                        f"{ship.get('reason', 'no reason given')}. Shipment needs manual booking.",
                           ship.get("reason") or "booking failed", po_id=po["po_id"], qty_kg=qty, agreed_price=agreed)
    res = {
        "status": "success", "po_id": po["po_id"], "qty_kg": qty, "agreed_price": agreed, "list_price": list_price,
        "total_PKR": round(agreed * qty, 2), "savings_vs_list_PKR": round((list_price - agreed) * qty, 2),
        "tracking_id": ship["tracking_id"], "eta_days": ship["eta_days"], "legs": ship["legs"], "note": ship["note"],
    }
    await emit("result", ME, "", f"Contract signed: {qty} kg @ PKR{agreed}/kg. Savings vs list: PKR{res['savings_vs_list_PKR']:,.0f}.", res)
    return {"result": res}


NODES = [("check", check_node), ("discover", discover_node), ("negotiate", negotiate_node),
         ("confirm", confirm_node), ("book", book_node)]


def build_graph():
    """check -> discover -> negotiate -> confirm -> book. Failures raise BuyerFailure; `result` ends early."""
    g = StateGraph(S)
    for name, fn in NODES:
        g.add_node(name, fn)
    g.set_entry_point(NODES[0][0])
    for (name, _), (nxt, _) in zip(NODES, NODES[1:]):
        g.add_conditional_edges(name, lambda st, nxt=nxt: END if st.get("result") else nxt, [nxt, END])
    g.add_edge(NODES[-1][0], END)
    return g.compile()


GRAPH = build_graph() if StateGraph and os.getenv("BUYER_ENGINE", "langgraph") != "plain" else None


async def _run_plain() -> dict:
    """Same nodes, run in order without LangGraph (fallback if it is not installed)."""
    st: S = {}
    for _, fn in NODES:
        st.update(await fn(st))
        if st.get("result"):
            break
    return st["result"]


async def run_order() -> dict:
    try:
        if GRAPH is not None:
            return (await GRAPH.ainvoke({}))["result"]
        return await _run_plain()
    except BuyerFailure as f:
        return await fail(f.stage, f.text, f.reason, **f.extra)
    except Exception as e:  # noqa  (agent down, timeout, bad reply...)
        return await fail("exception", f"Buyer flow aborted: {type(e).__name__}: {e}", f"{type(e).__name__}: {e}")


async def handle(d: dict) -> dict:
    if d.get("type") == "start_order":
        return await run_order()
    return {"type": "reject", "reason": "unknown type"}


add_a2a_routes(app, card, handle)
