"""Live Telegram seller. Shared A2A adapter matches the supplied repository contract."""
import math
import os
import re
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI

from shared.a2a import add_a2a_routes, make_card
from shared.config import url
from shared.events import emit
from services.real.telegram import TelegramSeller

WAIT = float(os.getenv("HUMAN_WAIT_SECONDS", "120"))
CAPACITY = int(os.getenv("HUMAN_CAPACITY_KG", "3000"))
LEAD = int(os.getenv("HUMAN_LEAD_DAYS", "3"))
CITY = os.getenv("HUMAN_CITY", "Lahore")
CURRENCY = "PKR"  # Preserve upstream contract; coordinate USD migration with team.
ME = "human"
bot = TelegramSeller(wait=WAIT)
SESS: dict = {}


@asynccontextmanager
async def lifespan(app):
    await bot.start()
    try:
        yield
    finally:
        await bot.close()


app = FastAPI(title="human-seller", lifespan=lifespan)
card = make_card("Live Seller (human via Telegram)",
                 "A real person quotes and negotiates through Telegram.",
                 url("human_seller"), ["quote_yarn", "negotiate_price", "confirm_po"])
card.update({"capacity_kg": CAPACITY, "lead_days": LEAD, "city": CITY})


def number(text):
    # Accept only a positive demo PKR/kg number, optionally prefixed with PKR or Rs.
    m = re.fullmatch(r"\s*(?:PKR|Rs\.?)?\s*(\d+(?:\.\d{1,2})?)\s*", text or "", flags=re.I)
    if not m:
        return None
    p = float(m.group(1))
    return p if math.isfinite(p) and p > 0 else None


def valid_positive(value):
    try:
        return type(value) in (int, float) and math.isfinite(value) and value > 0
    except OverflowError:
        return False


def yes(text):
    return (text or "").strip().casefold() in {"yes", "y", "haan", "han", "ha", "ji", "ji haan"}


def reject(lot, reason):
    return {"type": "reject", "reason": reason, "lot": lot}


async def report(out, description):
    await emit("a2a", ME, "broker", description, out)
    return out


async def handle(d):
    t, lot = d.get("type"), d.get("lot")
    if t == "invite":
        a = await bot.ask("Saude Baazi invites you to sell yarn. Reply YES to join or NO.")
        if yes(a):
            SESS.clear()  # New demo run; one invitation per market run.
            return {"type": "joined"}
        return {"type": "declined"}
    if t == "rfq":
        qty = d.get("qty_kg")
        if not valid_positive(qty) or qty > CAPACITY:
            return reject(lot, "invalid quantity or exceeds advertised capacity")
        reserved = sum(s["qty"] for s in SESS.values() if s["lot"] != "probe" and s["status"] in {"open", "pending", "accepted", "confirmed"})
        if lot != "probe" and reserved + qty > CAPACITY:
            return reject(lot, "seller capacity already reserved")
        a = await bot.ask(f"RFQ: {qty:,} kg combed cotton yarn. Reply with demo price per kg in PKR (upstream uses small simulated price values), or NO.")
        p = number(a)
        if p is None:
            return reject(lot, "no valid quote from seller")
        ses = uuid.uuid4().hex
        SESS[ses] = {"qty": qty, "ask": p, "status": "open", "lot": lot}
        out = {"type": "quote", "session": ses, "price": p, "qty_kg": qty,
               "round": 0, "lead_days": LEAD, "lot": lot}
        return await report(out, f"Human seller quoted PKR {p}/kg.")
    sid = d.get("session")
    s = SESS.get(sid)
    if not s or s["lot"] != lot:
        return reject(lot, "unknown session or lot mismatch")
    if t == "offer":
        price = d.get("price")
        rnd = d.get("round", 1)
        if s["status"] != "open" or not valid_positive(price):
            return reject(lot, "invalid offer or closed negotiation")
        # Lock session while waiting; simultaneous offers are rejected.
        s["status"] = "pending"
        a = await bot.ask(f"Buyer offers PKR {price}/kg for {s['qty']:,} kg (round {rnd}). "
                          "Reply YES, a counter price, or NO.")
        if yes(a):
            s.update(status="accepted", accepted_price=price)
            out = {"type": "accept", "session": sid, "price": price, "round": rnd, "lot": lot}
        elif (counter := number(a)) is not None:
            s.update(status="open", ask=counter)
            out = {"type": "counter", "session": sid, "price": counter, "round": rnd, "lot": lot}
        else:
            s["status"] = "rejected"
            return reject(lot, "seller declined or timed out")
        return await report(out, f"Human seller: {out['type']} PKR {out['price']}/kg.")
    if t == "confirm":
        price = d.get("price")
        if s["status"] == "confirmed" and price == s["accepted_price"]:
            return s["confirmation"]
        offered_price = s.get("accepted_price") if s["status"] == "accepted" else s["ask"]
        if s["status"] not in {"open", "accepted"} or lot == "probe" or not valid_positive(price) or price != offered_price:
            return reject(lot, "confirmation must match accepted offer")
        po = "PO-HUM-" + uuid.uuid4().hex[:8].upper()
        out = {"type": "confirmed", "po_id": po, "price": price, "qty_kg": s["qty"], "lot": lot}
        s.update(status="confirmed", accepted_price=price, confirmation=out)
        await bot.notify(f"DEMO {po} confirmed: {s['qty']:,} kg @ PKR {price}/kg. Not a binding purchase order.")
        return await report(out, f"{po} demo confirmation.")
    return reject(lot, f"unknown type {t}")


add_a2a_routes(app, card, handle)
