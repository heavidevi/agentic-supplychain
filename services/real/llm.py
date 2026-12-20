"""OpenAI-compatible JSON decisions; private limits never leave this module."""
import json
import logging
import math
import os
import re
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP

import httpx

log = logging.getLogger(__name__)


async def decide_json(system: str, user: str, timeout: float = 10) -> dict | None:
    key = os.getenv("LLM_API_KEY")
    if not key:
        return None
    base = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                base + "/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "model": os.getenv("LLM_MODEL", "llama-3.1-8b-instant"),
                    "temperature": 0.2,
                    "max_tokens": 150,
                    "messages": [
                        {"role": "system", "content": system + " Reply with ONLY a JSON object."},
                        {"role": "user", "content": user},
                    ],
                },
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
        content = content.strip()
        if content.startswith("```"):
            content = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", content, flags=re.I)
        parsed = json.loads(content)
        return parsed if isinstance(parsed, dict) else None
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        # Never log prompts, credentials, model output or private price bounds.
        log.info("LLM decision unavailable; rule-based fallback used")
        return None


@dataclass(frozen=True)
class PriceDecision:
    price: float
    reason: str
    used_llm: bool

    def event_fields(self) -> dict:
        return {"reason": self.reason, "used_llm": self.used_llm}


def _number(value) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _money(value, mode=ROUND_HALF_UP) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=mode)


def _bounded(value, lower, upper) -> float:
    low, high = _money(lower, ROUND_CEILING), _money(upper, ROUND_FLOOR)
    if low > high:
        raise ValueError("No valid cent-denominated price in negotiation range")
    return float(max(low, min(high, _money(value))))


def _validated(decision, key, lower, upper, fallback, fallback_reason) -> PriceDecision:
    if isinstance(decision, dict):
        value = decision.get(key)
        if _number(value) and lower <= value <= upper:
            try:
                price = _bounded(value, lower, upper)
                raw_reason = decision.get("reason")
                reason = " ".join(raw_reason.split())[:240] if isinstance(raw_reason, str) else ""
                return PriceDecision(price, (reason if not re.search(r"\d", reason) else "") or "LLM proposed a guarded price.", True)
            except ValueError:
                pass
    return PriceDecision(_bounded(fallback, lower, upper), fallback_reason, False)


async def buyer_bid(qty: float, bid: float, ask: float, rnd: int,
                    max_rounds: int, budget: float, *, fallback_price=None, currency="PKR") -> PriceDecision:
    """Call only when the buyer is countering; acceptance is handled upstream."""
    if not all(_number(x) for x in (qty, bid, ask, budget)):
        raise ValueError("Negotiation inputs must be finite numbers")
    if qty <= 0 or bid <= 0 or ask <= 0 or budget <= 0 or bid > min(ask, budget):
        raise ValueError("Buyer cannot counter inside an invalid negotiation range")
    upper = min(ask, budget)
    fallback = min(upper, bid + (ask - bid) * 0.5) if fallback_price is None else fallback_price
    j = await decide_json(
        'You negotiate textile procurement. Return {"bid": number, "reason": short sentence}.',
        f"Currency {currency}/kg. Buying {qty} kg yarn. Last bid {bid}, seller ask {ask}, round {rnd} of {max_rounds}. "
        "Raise gradually, never above the seller ask.",
    )
    return _validated(j, "bid", bid, upper, fallback, "Rule-based buyer concession.")


async def seller_counter(bid: float, ask: float, floor: float, give: float,
                         rnd: int, *, currency="PKR") -> PriceDecision:
    """Call only when the seller is countering, not after accepting a bid."""
    if not all(_number(x) for x in (bid, ask, floor, give)):
        raise ValueError("Negotiation inputs must be finite numbers")
    if bid <= 0 or ask <= 0 or floor <= 0 or not 0 <= give <= 1 or max(bid, floor) > ask:
        raise ValueError("Seller cannot counter inside an invalid negotiation range")
    lower = max(bid, floor)
    fallback = max(lower, ask - (ask - bid) * give)
    j = await decide_json(
        'You negotiate spinning-mill sales. Return {"price": number, "reason": short sentence}.',
        f"Currency {currency}/kg. Buyer bid {bid}, last ask {ask}, round {rnd}. Concede gradually.",
    )
    return _validated(j, "price", lower, ask, fallback, "Rule-based seller concession.")


async def broker_reason(public_summary: str) -> dict:
    """Optional explanation only. Existing deterministic lot allocation remains authoritative.
    Caller must supply public quantities, offers, logistics and outcomes, never secret limits.
    """
    j = await decide_json(
        'Explain the procurement broker’s public decision. Return {"reason": short sentence}.',
        public_summary,
    )
    reason = (j or {}).get("reason")
    if isinstance(reason, str) and reason.strip():
        return {"reason": " ".join(reason.split())[:240], "used_llm": True}
    return {"reason": "Broker used deterministic allocation rules.", "used_llm": False}
