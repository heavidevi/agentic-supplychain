"""Buyer negotiation strategy. Pure logic, no network/events: unit-testable without servers.

Urgency-based concession (Faratin-style time curve) with a BATNA walk-away:
  urgency 0 = relaxed (deadline >= URGENCY_HORIZON_DAYS), 1 = due now.
  Urgent buyers open closer to budget, concede faster and accept a wider ask/bid gap.
"""
from dataclasses import dataclass
from typing import Awaitable, Callable

# ---- Tuning knobs (all fractions of the secret budget unless noted) ----
URGENCY_HORIZON_DAYS = 30
OPEN_BASE, OPEN_URGENCY = 0.70, 0.12   # opening bid = budget * (base + k*urgency)
STEP_BASE, STEP_URGENCY = 0.35, 0.35   # share of the bid/ask gap closed per round
TOL_BASE, TOL_URGENCY = 1.02, 0.04     # accept ask if ask <= bid * tolerance
CEILING_FACTOR = 0.99                  # never bid the exact budget number


def urgency_from_deadline(deadline_days: int | None) -> float:
    """None -> relaxed (0.0); 0 or overdue -> 1.0."""
    if deadline_days is None:
        return 0.0
    return min(1.0, max(0.0, 1 - deadline_days / URGENCY_HORIZON_DAYS))


@dataclass(frozen=True)
class Strategy:
    budget: float
    urgency: float
    max_rounds: int

    @classmethod
    def for_order(cls, budget: float, deadline_days: int | None, max_rounds: int) -> "Strategy":
        return cls(budget, urgency_from_deadline(deadline_days), max_rounds)

    @property
    def ceiling(self) -> float:
        return round(self.budget * CEILING_FACTOR, 2)

    @property
    def tolerance(self) -> float:
        return TOL_BASE + TOL_URGENCY * self.urgency

    def opening(self) -> float:
        return round(self.budget * (OPEN_BASE + OPEN_URGENCY * self.urgency), 2)

    def should_accept_ask(self, bid: float, ask: float, rnd: int) -> bool:
        return ask <= self.budget and (ask <= bid * self.tolerance or rnd == self.max_rounds)

    def should_walk(self, bid: float, ask: float, prev_ask: float) -> bool:
        """At our ceiling and the supplier stopped moving above budget -> no deal possible."""
        return bid >= self.ceiling and ask > self.budget and ask >= prev_ask

    def next_bid(self, bid: float, ask: float, rnd: int) -> float:
        base = STEP_BASE + STEP_URGENCY * self.urgency
        step = base + (1 - base) * (rnd / self.max_rounds) ** 2  # later rounds concede more
        return max(bid, round(min(self.ceiling, bid + (ask - bid) * step), 2))  # never step backwards


@dataclass(frozen=True)
class Outcome:
    agreed: float | None      # None = no deal
    rounds: int
    last_ask: float
    rejected: dict | None = None  # supplier reply that was neither accept nor counter


SendOffer = Callable[[float, int], Awaitable[dict]]


async def negotiate(strategy: Strategy, list_price: float, send_offer: SendOffer,
                    next_bid_async: Callable[[float, float, int], Awaitable[float]] | None = None) -> Outcome:
    """Offer/counter loop. `send_offer(bid, round)` does the actual A2A call and returns the reply."""
    bid, ask, rnd = strategy.opening(), list_price, 0
    for rnd in range(1, strategy.max_rounds + 1):
        reply = await send_offer(bid, rnd)
        kind = reply.get("type")
        if kind == "accept":
            return Outcome(bid, rnd, ask)
        if kind != "counter":
            return Outcome(None, rnd, ask, rejected=reply)
        prev_ask, ask = ask, reply["price"]
        if strategy.should_accept_ask(bid, ask, rnd):
            return Outcome(ask, rnd, ask)
        if strategy.should_walk(bid, ask, prev_ask):
            break
        if rnd < strategy.max_rounds:
            bid = (await next_bid_async(bid, ask, rnd)) if next_bid_async else strategy.next_bid(bid, ask, rnd)
    return Outcome(None, rnd, ask)
