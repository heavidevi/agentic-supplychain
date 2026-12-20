"""Full buyer flow with in-memory fakes (MCP, A2A, events). Runs on both engines: LangGraph and plain."""
import asyncio
import json
import re

import pytest

import services.buyer.main as buyer
from services.buyer.tests.fakes import FakeSupplier, booked

BUDGET = 5.8
RESULT_FIELDS = {"status", "po_id", "qty_kg", "agreed_price", "list_price", "total_PKR",
                 "savings_vs_list_PKR", "tracking_id", "eta_days", "legs", "note"}


@pytest.fixture(params=["langgraph", "plain"])
def env(request, monkeypatch):
    """Wire the buyer to fakes; returns a dict the test can tweak before running."""
    if request.param == "plain":
        monkeypatch.setattr(buyer, "GRAPH", None)
    state = {"budget": BUDGET, "deadline": 21, "supplier": FakeSupplier(), "logistics_up": True, "events": []}

    async def call_tool(server, tool, args=None, caller="", quiet=False):
        return {"get_order": {"product": "Socks", "qty_pairs": 50000, "yarn_per_pair_kg": 0.10,
                              "destination": "Hamburg, DE", "deadline_days": state["deadline"]},
                "get_inventory": {"combed_cotton_yarn_kg": 4000},
                "get_budget": {"max_price_PKR_per_kg": state["budget"]}}[tool]

    async def emit(kind, source, target="", text="", data=None):
        state["events"].append({"kind": kind, "source": source, "target": target, "text": text, "data": data or {}})

    async def send(base, data, timeout=180):
        if data["type"] == "book":
            if not state["logistics_up"]:
                raise ConnectionError("down")
            return booked(data["qty_kg"])
        return state["supplier"].handle(data)

    async def fetch_card(base):
        return {"name": "Fake Supplier", "skills": [{"id": "quote_yarn"}]}

    async def say(prompt, fallback):
        return fallback

    async def pause():
        return None

    for name, fn in dict(call_tool=call_tool, emit=emit, send=send, fetch_card=fetch_card, say=say, pause=pause).items():
        monkeypatch.setattr(buyer, name, fn)
    return state


def run(state):
    return asyncio.run(buyer.run_order())


def finals(state):
    return [e for e in state["events"] if e["kind"] in ("result", "error")]


def budget_leaked(state, budget):
    blob = json.dumps(state["events"])
    return re.search(rf"(?<![\d.]){re.escape(str(budget))}0*(?!\d)", blob) is not None


def test_success_emits_contract_result(env):
    res = run(env)
    assert res["status"] == "success" and res["agreed_price"] == 4.94
    assert RESULT_FIELDS <= res.keys()
    [final] = finals(env)
    assert final["kind"] == "result" and final["data"] == res
    assert not budget_leaked(env, BUDGET)


def test_walk_away_emits_one_clean_error(env):
    env["budget"] = 4.0
    res = run(env)
    [final] = finals(env)
    assert final["kind"] == "error" and "No deal within budget" in final["text"]
    assert res == final["data"] and res["stage"] == "negotiation" and res["status"] == "failed"
    assert not budget_leaked(env, 4.0)


def test_supplier_rejects_rfq(env):
    env["supplier"] = FakeSupplier(stock=100)
    res = run(env)
    assert res["stage"] == "rfq" and finals(env)[0]["text"] == "Supplier rejected RFQ: insufficient stock"


def test_logistics_down_after_po(env):
    env["logistics_up"] = False
    res = run(env)
    assert res["stage"] == "logistics" and res["po_id"] == "PO-TEST"
    assert "confirmed but logistics booking failed" in finals(env)[0]["text"]


def test_urgency_event_has_no_budget(env):
    env["deadline"] = 5
    res = run(env)
    info = [e for e in env["events"] if "urgency" in e["data"]]
    assert info and info[0]["data"]["urgency"] == 0.83
    assert res["agreed_price"] == 5.41
    assert not budget_leaked(env, BUDGET)


def test_offer_messages_keep_contract_fields(env):
    run(env)
    offers = [e["data"] for e in env["events"] if e["data"].get("type") == "offer"]
    assert offers and all({"type", "session", "price", "round", "message"} <= o.keys() for o in offers)
    assert [o["round"] for o in offers] == list(range(1, len(offers) + 1))
