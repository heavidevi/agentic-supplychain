"""Logistics agent = TCS Logistics (port 8003). Owner: Dev3.
A2A IN: book  {qty_kg, origin, destination}  ->  OUT: booked {tracking_id, legs, eta_days}"""
import asyncio
import os
import uuid

from fastapi import FastAPI

from shared.a2a import add_a2a_routes, make_card
from shared.config import url
from shared.events import emit
from services.real.live_data import route, rain_risk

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
    origin = d.get("origin", "Lahore").split(",")[-1].strip()
    destination = d.get("destination", "Faisalabad").split(",")[-1].strip()
    r1, r2, weather = None, None, None
    if os.getenv("REAL_LIVE_DATA", "1") == "1":
        r1, r2, weather = await asyncio.gather(route(origin, destination), route("Faisalabad", "Karachi"), rain_risk(origin))
    for leg, real in zip(legs, (r1, r2)):
        leg.update(real or {})
        leg["route_source"] = "OSRM" if real else "sim"
    delay = weather["delay_days"] if weather else 0
    note = f"Routing: {r1['km']} km / {r1['hours']}h (OSRM)" if r1 else "Routing: simulated estimate"
    note += f"; 3-day precipitation {weather['mm_3d']} mm (Open-Meteo), +{delay} day modelled rain delay" if weather else "; weather unavailable (sim buffer)"
    out = {"type": "booked", "tracking_id": tid, "legs": legs, "eta_days": 7 + delay, "carrier": "TCS Logistics",
           "sla_penalty_pct": 2, "note": note,
           "weather_source": "Open-Meteo" if weather else "sim", "weather": weather, "booking_simulated": True}
    await emit("a2a", ME, "buyer", f"Demo booking {qty} kg: tracking {tid}, ETA {out['eta_days']} days, SLA penalty 2%/day. {note}.",
               {"type": "booked", **out})
    return out


add_a2a_routes(app, card, handle)
