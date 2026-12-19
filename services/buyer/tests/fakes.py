"""In-memory test doubles for the buyer: a rule-based supplier and a logistics agent. No servers needed."""


class FakeSupplier:
    """Accepts a bid >= max(floor, ask*0.97), otherwise counters at the midpoint (never below floor)."""

    def __init__(self, list_price=6.50, floor=4.83, stock=20000):
        self.list_price, self.floor, self.stock = list_price, floor, stock
        self.ask = list_price
        self.offers: list[float] = []

    def handle(self, d: dict) -> dict:
        t = d["type"]
        if t == "rfq":
            if d["qty_kg"] > self.stock:
                return {"type": "reject", "reason": "insufficient stock"}
            return {"type": "quote", "session": "s1", "price": self.list_price, "qty_kg": d["qty_kg"], "round": 0}
        if t == "offer":
            bid, rnd = d["price"], d["round"]
            self.offers.append(bid)
            if bid >= max(self.floor, self.ask * 0.97):
                return {"type": "accept", "session": "s1", "price": bid, "round": rnd}
            self.ask = max(self.floor, round((self.ask + bid) / 2, 2))
            return {"type": "counter", "session": "s1", "price": self.ask, "round": rnd, "message": "counter"}
        if t == "confirm":
            if d["price"] < self.floor:
                return {"type": "reject", "reason": "below minimum"}
            return {"type": "confirmed", "po_id": "PO-TEST", "price": d["price"], "qty_kg": 1050}
        return {"type": "reject", "reason": f"unknown type {t}"}

    async def send_offer(self, bid: float, rnd: int) -> dict:
        return self.handle({"type": "offer", "session": "s1", "price": bid, "round": rnd})


def booked(qty_kg: float) -> dict:
    return {"type": "booked", "tracking_id": "TCS-TEST", "eta_days": 7, "carrier": "Test",
            "sla_penalty_pct": 2, "note": "test", "legs": [{"leg": "a -> b", "eta_days": 7}]}
