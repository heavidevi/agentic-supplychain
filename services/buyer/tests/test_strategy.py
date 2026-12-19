"""Pure strategy tests (no servers). Run: python -m pytest services/buyer/tests"""
import asyncio

import pytest

from services.buyer.strategy import Strategy, negotiate, urgency_from_deadline
from services.buyer.tests.fakes import FakeSupplier

MAX_ROUNDS = 6


def run(budget, deadline, supplier=None):
    sup = supplier or FakeSupplier()
    out = asyncio.run(negotiate(Strategy.for_order(budget, deadline, MAX_ROUNDS), sup.list_price, sup.send_offer))
    return out, sup


@pytest.mark.parametrize("deadline,expected", [(None, 0.0), (45, 0.0), (30, 0.0), (21, 0.3), (15, 0.5), (0, 1.0), (-3, 1.0)])
def test_urgency_from_deadline(deadline, expected):
    assert urgency_from_deadline(deadline) == pytest.approx(expected)


def test_urgent_buyer_opens_higher_and_concedes_faster():
    relaxed, urgent = Strategy.for_order(5.8, 30, MAX_ROUNDS), Strategy.for_order(5.8, 2, MAX_ROUNDS)
    assert urgent.opening() > relaxed.opening()
    assert urgent.next_bid(4.5, 5.5, 1) > relaxed.next_bid(4.5, 5.5, 1)
    assert urgent.tolerance > relaxed.tolerance


def test_next_bid_never_goes_back_or_above_ceiling():
    s = Strategy.for_order(4.0, 21, MAX_ROUNDS)
    assert s.next_bid(3.9, 3.5, 2) == 3.9          # ask below bid -> keep bid
    assert s.next_bid(3.9, 9.0, 5) == s.ceiling    # huge ask -> capped
    assert s.ceiling < s.budget


def test_default_scenario_matches_live_demo():
    out, sup = run(5.8, 21)
    assert (out.agreed, out.rounds) == (4.94, 3)
    assert sup.offers == [4.27, 4.79, 4.94]


def test_more_urgency_means_higher_price():
    prices = [run(5.8, d)[0].agreed for d in (30, 21, 5)]
    assert prices == sorted(prices) and prices[0] < prices[-1]


def test_walk_away_when_budget_below_supplier_floor():
    out, sup = run(4.0, 21)
    assert out.agreed is None
    assert out.rounds < MAX_ROUNDS                 # BATNA: stops early, no wasted rounds
    assert out.last_ask == 4.83


@pytest.mark.parametrize("budget", [4.0, 4.9, 5.0, 5.8, 6.5])
@pytest.mark.parametrize("deadline", [30, 21, 10, 5, 0])
def test_never_overpays_and_never_bids_the_budget(budget, deadline):
    out, sup = run(budget, deadline)
    assert all(b < budget for b in sup.offers)     # exact secret never sent
    assert sup.offers == sorted(sup.offers)        # monotonic bids
    if out.agreed is not None:
        assert out.agreed <= budget


def test_supplier_reject_mid_negotiation_is_reported():
    class Rejecting(FakeSupplier):
        async def send_offer(self, bid, rnd):
            return {"type": "reject", "reason": "unknown session"}

    out, _ = run(5.8, 21, Rejecting())
    assert out.agreed is None and out.rejected == {"type": "reject", "reason": "unknown session"}
