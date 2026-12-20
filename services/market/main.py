"""SAUDE BAAZI — Market layer. ONE FILE, port 8004.  Place at: services/market/main.py  (+ empty __init__.py)

What it adds on top of the existing system (nothing existing is rewritten):
  * a MARKETPLACE of many seller agents (each its own A2A agent + Agent Card, mounted under /sellers/<id>)
  * a BROKER agent (this service root) that takes a BIG order, uses own stock first (Nishat MCP),
    splits the rest into LARGE + SMALL lots, negotiates all lots IN PARALLEL with different sellers,
  * an OUTREACH agent: if the marketplace can't cover the demand it invites sellers from EXTERNAL portals
    (invite -> reply/follow-up -> onboarding -> quote), then re-plans,
  * books every lot with the existing TCS Logistics agent (A2A) and emits one consolidated result.
Seller floor prices are private inside each seller agent and are never sent in any message/event.
All sellers/portals are SIMULATED demo data. A2A messages = same protocol as docs/CONTRACTS.md (rfq/quote/offer/counter/accept/confirm).
"""
import asyncio
import os
import uuid
from statistics import mean

from fastapi import APIRouter, FastAPI

from shared.a2a import add_a2a_routes, fetch_card, make_card, send
from shared.config import STEP_DELAY, url
from shared.events import emit
from shared.mcp import call_tool
from services.real.llm import buyer_bid, seller_counter

app = FastAPI(title="saude-baazi-market")
BROKER = "broker"

# ---------------------------------------------------------------- simulated participants
# member=True  -> already on Saude Baazi.   member=False -> lives on an external portal (needs outreach)
SELLERS = [
    dict(id="sapphire", name="Sapphire Mills (sim)", city="Lahore", capacity_kg=9000, list_price=6.30, floor=4.55, lead_days=4, give=0.40, member=True),
    dict(id="kohinoor", name="Kohinoor Spinning (sim)", city="Faisalabad", capacity_kg=7000, list_price=6.10, floor=4.70, lead_days=3, give=0.50, member=True),
    dict(id="crescent", name="Crescent Yarn (sim)", city="Faisalabad", capacity_kg=2500, list_price=6.00, floor=4.80, lead_days=2, give=0.60, member=True),
    dict(id="spot", name="Sargodha Spot Traders (sim)", city="Sargodha", capacity_kg=1200, list_price=6.40, floor=4.90, lead_days=1, give=0.70, member=True),
    dict(id="multan", name="Multan Fibre Co (sim)", city="Multan", capacity_kg=6000, list_price=5.95, floor=4.60, lead_days=5, give=0.50, member=False,
         portal="YarnBazaar (sim)", channel="portal API invite", reply="join"),
    dict(id="sialkot", name="Sialkot Yarn House (sim)", city="Sialkot", capacity_kg=4000, list_price=6.05, floor=4.75, lead_days=4, give=0.50, member=False,
         portal="TradeLink PK (sim)", channel="WhatsApp Business", reply="join"),
    dict(id="gujrat", name="Gujrat Mills (sim)", city="Gujrat", capacity_kg=5000, list_price=5.90, floor=4.50, lead_days=3, give=0.50, member=False,
         portal="TradeLink PK (sim)", channel="email", reply="silent"),
]
if os.getenv("TELEGRAM_BOT_TOKEN"):
    SELLERS.append(dict(id="human", name="Live Seller (human)", city=os.getenv("HUMAN_CITY", "Lahore"),
                        capacity_kg=int(os.getenv("HUMAN_CAPACITY_KG", "3000")), list_price=0, floor=0,
                        lead_days=int(os.getenv("HUMAN_LEAD_DAYS", "3")), give=0, member=False,
                        portal="Telegram (live)", channel="Telegram message", reply="join", agent_url=url("human_seller")))
BY_ID = {s["id"]: s for s in SELLERS}
MEMBERS: set = set()


def reset_state():
    MEMBERS.clear()
    for s in SELLERS:
        s["stock"] = s["capacity_kg"]
        if s["member"]:
            MEMBERS.add(s["id"])


reset_state()


def base(sid):
    return BY_ID[sid].get("agent_url") or f"{url('market')}/sellers/{sid}"


# ---------------------------------------------------------------- seller agents (each = its own A2A agent)
def mount_seller(s):
    sid, sessions = s["id"], {}
    router = APIRouter(prefix=f"/sellers/{sid}")
    card = make_card(s["name"], f"Combed cotton yarn supplier, {s['city']}", base(sid),
                     ["quote_yarn", "negotiate_price", "confirm_po"])
    card.update({"capacity_kg": s["capacity_kg"], "lead_days": s["lead_days"], "city": s["city"]})

    async def say_(kind, text, data):
        await emit("a2a", sid, BROKER, text, {"type": kind, **data})

    async def handle(d):
        t, lot = d.get("type"), d.get("lot")
        if t == "rfq":
            q = d["qty_kg"]
            if q > s["stock"]:
                out = {"type": "reject", "reason": "insufficient capacity", "lot": lot}
                await say_("reject", "Cannot supply that quantity.", out)
                return out
            disc = 0.07 if q >= 8000 else 0.04 if q >= 5000 else 0.0   # volume tiers
            ask = round(s["list_price"] * (1 - disc), 2)
            ses = uuid.uuid4().hex[:8]
            sessions[ses] = {"ask": ask, "min": round(s["floor"] * 1.05, 2), "qty": q}
            out = {"type": "quote", "session": ses, "price": ask, "qty_kg": q, "round": 0, "lead_days": s["lead_days"], "lot": lot}
            await say_("quote", f"Quote {q:,} kg @ PKR{ask}/kg, lead time {s['lead_days']}d.", out)
            return out
        ses = sessions.get(d.get("session"))
        if not ses:
            return {"type": "reject", "reason": "unknown session"}
        if t == "offer":
            bid, rnd = d["price"], d.get("round", 1)
            if bid >= max(ses["min"], ses["ask"] * 0.97):
                out = {"type": "accept", "session": d["session"], "price": bid, "round": rnd, "lot": lot}
                await say_("accept", f"PKR{bid}/kg works. Please confirm the PO.", out)
                return out
            decision = await seller_counter(bid, ses["ask"], ses["min"], s["give"], rnd)
            ses["ask"] = decision.price
            out = {"type": "counter", "session": d["session"], "price": ses["ask"], "round": rnd,
                   "lot": lot, **decision.event_fields()}
            await say_("counter", f"Best I can do: PKR{ses['ask']}/kg. {decision.reason}", out)
            return out
        if t == "confirm":
            if d["price"] < ses["min"] or ses["qty"] > s["stock"]:
                return {"type": "reject", "reason": "cannot confirm"}
            s["stock"] -= ses["qty"]
            po = f"PO-{sid[:3].upper()}-{uuid.uuid4().hex[:5].upper()}"
            out = {"type": "confirmed", "po_id": po, "price": d["price"], "qty_kg": ses["qty"], "lot": lot}
            await say_("confirmed", f"{po} confirmed: {ses['qty']:,} kg @ PKR{d['price']}/kg.", out)
            return out
        return {"type": "reject", "reason": f"unknown type {t}"}

    add_a2a_routes(router, card, handle)
    app.include_router(router)


for _s in SELLERS:
    if not _s.get("agent_url"):
        mount_seller(_s)


# ---------------------------------------------------------------- broker helpers
async def pause(mult=1.0):
    await asyncio.sleep(STEP_DELAY * mult)


async def a2a(target, base_url, data, text, lot=None):
    data = {**data, "lot": lot}
    await emit("a2a", BROKER, target, text, data)
    await pause()
    try:
        r = await send(base_url, data)
    except Exception:
        if target != "human":
            raise
        r = {"type": "reject", "reason": "live seller unavailable", "lot": lot}
    await pause()
    return r


def public(s):  # NEVER includes floor
    return {"id": s["id"], "name": s["name"], "city": s["city"], "capacity_kg": s["capacity_kg"],
            "member": s["id"] in MEMBERS, "portal": s.get("portal"), "lead_days": s["lead_days"]}


async def prequote(ids, need):
    """RFQ probe to rank sellers. Seller capacity is read from its Agent Card (discovery)."""
    async def one(sid):
        b = base(sid)
        try:
            card = await fetch_card(b)
        except Exception:
            if sid == "human":
                return None
            raise
        await emit("a2a", BROKER, sid, f"Discovered '{card['name']}' via Agent Card (capacity {card['capacity_kg']:,} kg).",
                   {"type": "discovery"})
        probe = min(card["capacity_kg"], need)
        q = await a2a(sid, b, {"type": "rfq", "qty_kg": probe}, f"Probe RFQ: {probe:,} kg?", "probe")
        return {"id": sid, "cap": card["capacity_kg"], "price": q["price"], "lead": q.get("lead_days")} if q["type"] == "quote" else None
    return [r for r in await asyncio.gather(*[one(i) for i in ids]) if r]


def allocate(need, quotes):
    plan, left = [], need
    for q in sorted(quotes, key=lambda x: x["price"]):
        if left <= 0:
            break
        take = min(q["cap"], left)
        plan.append({"seller": q["id"], "qty_kg": take, "est_price": q["price"]})
        left -= take
    plan.sort(key=lambda p: -p["qty_kg"])
    for i, p in enumerate(plan, 1):
        p["id"] = f"L{i}"
        p["kind"] = "large" if p["qty_kg"] >= 0.2 * need else "small"
    return plan, left


async def outreach(shortfall):
    """Invite sellers from external portals; returns ids that joined."""
    ext = [s for s in SELLERS if s["id"] not in MEMBERS]
    await emit("market", BROKER, "", f"Marketplace is short by {shortfall:,} kg. Outreach agent contacting {len(ext)} sellers on external portals.",
               {"phase": "outreach_start", "shortfall_kg": shortfall})
    joined = []

    async def one(s):
        await emit("market", BROKER, s["id"], f"Invite to {s['name']} via {s['channel']} ({s['portal']}).",
                   {"phase": "outreach_send", "seller": s["id"], "portal": s["portal"], "channel": s["channel"]})
        await pause(1.5)
        if s.get("agent_url"):
            try:
                r = await send(s["agent_url"], {"type": "invite"}, timeout=175)
            except Exception:
                r = {"type": "declined"}
            if r.get("type") != "joined":
                await emit("market", BROKER, s["id"], "Live seller declined or unavailable.",
                           {"phase": "outreach_reply", "seller": s["id"], "status": "no_reply"})
                return
        if s["reply"] == "silent":
            await emit("market", BROKER, s["id"], f"No reply from {s['name']}. Follow-up sent.",
                       {"phase": "outreach_reply", "seller": s["id"], "status": "followup"})
            await pause(1.5)
            await emit("market", BROKER, s["id"], f"{s['name']} still silent. Moving on.",
                       {"phase": "outreach_reply", "seller": s["id"], "status": "no_reply"})
            return
        MEMBERS.add(s["id"])
        joined.append(s["id"])
        await emit("market", s["id"], BROKER, f"{s['name']} accepted and joined Saude Baazi.",
                   {"phase": "outreach_reply", "seller": s["id"], "status": "joined"})
        await emit("market", BROKER, "", "Registry updated.", {"phase": "registry", "sellers": [public(x) for x in SELLERS]})
    await asyncio.gather(*[one(s) for s in ext])
    return joined


async def negotiate_lot(lot, max_price, dest):
    s, qty, small = BY_ID[lot["seller"]], lot["qty_kg"], lot["kind"] == "small"
    b, lid = base(s["id"]), lot["id"]
    max_rounds, step = (3, 0.7) if small else (6, 0.5)    # small lots: quick spot deal; large: longer haggle
    fail = lambda why: {"lot": lid, "ok": False, "seller": s["id"], "qty_kg": qty, "reason": why}
    q = await a2a(s["id"], b, {"type": "rfq", "qty_kg": qty}, f"[{lid}] RFQ {qty:,} kg", lid)
    if q["type"] != "quote":
        await emit("market", BROKER, s["id"], f"[{lid}] {s['name']} rejected: {q.get('reason')}", {"phase": "lot_failed", "lot": lid, "reason": q.get("reason")})
        return fail(q.get("reason"))
    ses, quote0, bid, agreed = q["session"], q["price"], round(max_price * 0.76, 2), None
    ceiling = max(bid, round(max_price * 0.99, 2))  # never disclose exact private cap in a counter
    decision_fields = {"used_llm": False, "reason": "Rule-based opening bid."}
    for rnd in range(1, max_rounds + 1):
        msg = f"[{lid}] Offer PKR{bid}/kg for {qty:,} kg ({'spot lot' if small else 'volume lot'}). {decision_fields['reason']}"
        r = await a2a(s["id"], b, {"type": "offer", "session": ses, "price": bid, "round": rnd,
                                     **decision_fields}, msg, lid)
        if r["type"] == "accept":
            agreed = bid
            break
        if r.get("type") != "counter":
            return fail(r.get("reason", "seller did not counter"))
        ask = r["price"]
        if ask <= max_price and (ask <= bid * 1.04 or rnd == max_rounds):
            agreed = ask
            break
        if rnd < max_rounds:
            decision = await buyer_bid(qty, bid, ask, rnd, max_rounds, ceiling,
                                       fallback_price=round(min(ceiling, bid + (ask - bid) * step), 2))
            bid, decision_fields = decision.price, decision.event_fields()
    if agreed is None:
        await emit("market", BROKER, s["id"], f"[{lid}] No deal within budget with {s['name']}.", {"phase": "lot_failed", "lot": lid, "reason": "no deal within budget"})
        return fail("no deal within budget")
    po = await a2a(s["id"], b, {"type": "confirm", "session": ses, "price": agreed}, f"[{lid}] Deal PKR{agreed}/kg. Confirming PO.", lid)
    if po["type"] != "confirmed":
        await emit("market", s["id"], BROKER, f"[{lid}] Confirmation rejected by {s['name']}: {po.get('reason', 'cannot confirm')}.",
                   {"phase": "lot_failed", "lot": lid, "reason": po.get("reason", "cannot confirm")})
        return fail(po.get("reason"))
    ship = await a2a("logistics", url("logistics"),
                     {"type": "book", "qty_kg": qty, "origin": f"{s['name']}, {s['city']}", "destination": dest},
                     f"[{lid}] Book transport {s['city']} -> {dest}.", lid)
    res = {"lot": lid, "ok": True, "kind": lot["kind"], "seller": s["id"], "seller_name": s["name"], "qty_kg": qty,
           "price": agreed, "quote": quote0, "po_id": po["po_id"], "lead_days": s["lead_days"],
           "tracking_id": ship["tracking_id"], "eta_days": ship["eta_days"]}
    await emit("market", s["id"], BROKER, f"[{lid}] Locked {qty:,} kg @ PKR{agreed}/kg, PO {po['po_id']}, tracking {ship['tracking_id']}.",
               {"phase": "lot_done", **res})
    return res


async def negotiate_with_fallback(lot, max_price, dest, quotes, available, lock):
    result = await negotiate_lot(lot, max_price, dest)
    if result["ok"]:
        return result
    attempted = {lot["seller"]}
    async with lock:
        available[lot["seller"]] = available.get(lot["seller"], 0) + lot["qty_kg"]

    while True:
        async with lock:
            candidate = next((
                quote for quote in sorted(quotes, key=lambda item: item["price"])
                if quote["id"] not in attempted and available.get(quote["id"], 0) >= lot["qty_kg"]
            ), None)
            if candidate:
                attempted.add(candidate["id"])
                available[candidate["id"]] -= lot["qty_kg"]
        if candidate is None:
            return result

        await emit("market", BROKER, candidate["id"],
                   f"[{lot['id']}] Moving on after rejection; retrying {lot['qty_kg']:,} kg with {BY_ID.get(candidate['id'], {}).get('name', candidate['id'])}.",
                   {"phase": "lot_retry", "lot": lot["id"], "from_seller": result["seller"], "to_seller": candidate["id"], "qty_kg": lot["qty_kg"]})
        result = await negotiate_lot({**lot, "seller": candidate["id"]}, max_price, dest)
        if result["ok"]:
            return result
        async with lock:
            available[candidate["id"]] += lot["qty_kg"]


# ---------------------------------------------------------------- the whole scenario
async def run_big_order(order):
    reset_state()
    run_id = order.get("_gateway_run")
    try:
        await call_tool("nishat_mcp", "reset", quiet=True)
    except Exception:
        pass
    total, max_price = int(order.get("qty_kg", 46000)), float(order.get("max_price", 5.90))
    dest = order.get("destination", "Nishat Mills, Lahore")
    await emit("market", BROKER, "", f"Registry loaded: {len(MEMBERS)} sellers on Saude Baazi, {len(SELLERS) - len(MEMBERS)} on external portals.",
               {"phase": "registry", "run_id": run_id, "sellers": [public(x) for x in SELLERS]})
    await pause()

    # 1) own stock first (private MCP)
    stock = (await call_tool("nishat_mcp", "get_stock", caller=BROKER))["stock_kg"]
    own = int(min(stock, total))
    if own:
        await call_tool("nishat_mcp", "reserve_stock", {"kg": own}, caller=BROKER)
    need = total - own
    await emit("info", BROKER, "", f"BIG ORDER {total:,} kg. Own stock covers {own:,} kg. Must source {need:,} kg from the market.",
               {"phase": "order", "run_id": run_id, "total_kg": total, "own_kg": own, "need_kg": need})
    await pause()

    # 2) probe market -> plan -> outreach if short -> re-plan
    quotes = await prequote(sorted(MEMBERS), need)
    plan, left = allocate(need, quotes)
    await emit("market", BROKER, "", f"Interim plan covers {need - left:,} of {need:,} kg." + (f" Short by {left:,} kg." if left else ""),
               {"phase": "plan", "run_id": run_id, "final": not left, "total_kg": total, "own_kg": own, "need_kg": need, "lots": plan})
    if left > 0:
        joined = await outreach(left)
        if joined:
            quotes += await prequote(joined, need)
            plan, left = allocate(need, quotes)
    await emit("market", BROKER, "", f"FINAL PLAN: {len(plan)} lots ({sum(p['kind'] == 'large' for p in plan)} large, {sum(p['kind'] == 'small' for p in plan)} small)"
               + (f", unfilled {left:,} kg" if left else ""),
               {"phase": "plan", "run_id": run_id, "final": True, "total_kg": total, "own_kg": own, "need_kg": need, "lots": plan, "unfilled_kg": left})
    await pause()

    # 3) negotiate ALL lots in parallel
    assigned = {p["seller"]: p["qty_kg"] for p in plan}
    available = {quote["id"]: max(0, quote["cap"] - assigned.get(quote["id"], 0)) for quote in quotes}
    fallback_lock = asyncio.Lock()
    results = await asyncio.gather(*[
        negotiate_with_fallback(p, max_price, dest, quotes, available, fallback_lock)
        for p in plan
    ])
    ok = [r for r in results if r["ok"]]
    bought = sum(r["qty_kg"] for r in ok)
    spend = sum(r["qty_kg"] * r["price"] for r in ok)
    avg = round(spend / bought, 2) if bought else 0
    market_avg = mean(q["price"] for q in quotes) if quotes else 0
    unfilled = need - bought
    res = {"status": "success" if not unfilled else "partial", "total_kg": total, "own_kg": own, "purchased_kg": bought,
           "unfilled_kg": unfilled, "avg_price": avg, "total_PKR": round(spend, 2), "market_avg_quote": round(market_avg, 2),
           "savings_PKR": round((market_avg - avg) * bought, 2), "lead_days": max([r["lead_days"] for r in ok], default=0),
           "lots": ok, "failed": [r for r in results if not r["ok"]]}
    res["run_id"] = run_id
    await emit("result", BROKER, "", f"Secured {own + bought:,}/{total:,} kg. Blended PKR{avg}/kg across {len(ok)} lots. Saved PKR{res['savings_PKR']:,.0f} vs market avg quote.", res)
    return res


async def handle(d):
    if d.get("type") == "big_order":
        return await run_big_order(d)
    return {"type": "reject", "reason": "unknown type"}


add_a2a_routes(app, make_card("Saude Baazi Broker", "Splits big orders into lots, negotiates in parallel, runs outreach.",
                              url("market"), ["big_order", "outreach", "multi_lot_negotiation"]), handle)
