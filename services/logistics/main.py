"""Logistics agent = TCS Logistics (port 8003). Owner: Dev3.
A2A IN: book  {qty_kg, origin, destination}  ->  OUT: booked {tracking_id, legs, eta_days}"""
import uuid

from fastapi import FastAPI

from shared.a2a import add_a2a_routes, make_card
from shared.config import url
from shared.events import emit

app = FastAPI(title="logistics-agent")
ME = "logistics"
card = make_card("TCS Logistics Agent", "Books containers and port slots (Lahore -> Faisalabad -> Karachi Port).",
                 url("logistics"), ["book_container", "port_slot"])


async def handle(d: dict) -> dict:
    if d.get("type") != "book":
        return {"type": "reject", "reason": "unknown type"}
    qty = d["qty_kg"]
    tid = "TCS-" + uuid.uuid4().hex[:8].upper()
    legs = [
        {"leg": f"Yarn {d.get('origin', 'Nishat, Lahore')} -> {d.get('destination', 'Interloop, Faisalabad')}", "eta_days": 2},
        {"leg": "Finished socks Faisalabad -> Karachi Port (export slot)", "eta_days": 5},
    ]
    out = {"type": "booked", "tracking_id": tid, "legs": legs, "eta_days": 7, "carrier": "TCS Logistics",
           "sla_penalty_pct": 2, "note": "+1 day buffer added for gas/power loadshedding risk"}
    await emit("a2a", ME, "buyer", f"Booked {qty} kg: tracking {tid}, ETA {out['eta_days']} days, SLA penalty 2%/day.",
               {"type": "booked", **out})
    return out


add_a2a_routes(app, card, handle)
