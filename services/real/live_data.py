"""Cached road routing, precipitation forecast and USD/PKR reference rates."""
import math
import time
from urllib.parse import urlencode

import httpx

_CACHE: dict = {}
CITIES = {
    "Lahore": (31.5204, 74.3587),
    "Faisalabad": (31.4504, 73.1350),
    "Karachi": (24.8607, 67.0011),
    "Multan": (30.1575, 71.5249),
    "Sialkot": (32.4945, 74.5229),
    "Gujrat": (32.5731, 74.0789),
    "Sargodha": (32.0740, 72.6861),
}


def _coordinates(city):
    normalized = str(city).strip().casefold()
    return next(coords for name, coords in CITIES.items() if name.casefold() == normalized)


async def _get(url, ttl=600):
    hit = _CACHE.get(url)
    if hit and time.monotonic() - hit[0] < ttl:
        return hit[1]
    async with httpx.AsyncClient(timeout=8) as client:
        r = await client.get(url)
        r.raise_for_status()
        data = r.json()
    _CACHE[url] = (time.monotonic(), data)
    return data


def _nonnegative(x):
    if type(x) not in (int, float) or not math.isfinite(x) or x < 0:
        raise ValueError("Invalid API number")
    return x


async def route(a: str, b: str):
    try:
        la, lo = _coordinates(a)
        lb, lob = _coordinates(b)
        data = await _get(
            f"https://router.project-osrm.org/route/v1/driving/{lo},{la};{lob},{lb}?overview=false",
            ttl=86400,
        )
        if data.get("code") != "Ok":
            return None
        r = data["routes"][0]
        return {"km": round(_nonnegative(r["distance"]) / 1000),
                "hours": round(_nonnegative(r["duration"]) / 3600, 1)}
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, StopIteration, AttributeError, OverflowError):
        return None


async def rain_risk(city: str):
    try:
        la, lo = _coordinates(city)
        q = urlencode({"latitude": la, "longitude": lo, "daily": "precipitation_sum",
                       "forecast_days": 3, "timezone": "auto"})
        d = await _get("https://api.open-meteo.com/v1/forecast?" + q)
        values = d["daily"]["precipitation_sum"]
        if len(values) != 3:
            return None
        total = sum(_nonnegative(v) for v in values)
        return {"mm_3d": round(total, 1), "delay_days": int(total > 20)}
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, StopIteration, AttributeError, OverflowError):
        return None


async def usd_pkr():
    try:
        data = await _get("https://open.er-api.com/v6/latest/USD", ttl=3600)
        if data.get("result") != "success":
            return None
        rate = _nonnegative(data["rates"]["PKR"])
        return rate if rate > 0 else None
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return None
