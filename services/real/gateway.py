"""Additive API endpoints; include router before the gateway's static mount."""
from fastapi import APIRouter

from services.real.live_data import usd_pkr
from services.real.prospects import prospects
from services.real.reference import reference_prices

router = APIRouter()


@router.get("/api/fx")
async def fx():
    rate = await usd_pkr()
    return {"usd_pkr": rate, "source": "https://open.er-api.com/v6/latest/USD",
            "status": "available" if rate is not None else "unavailable"}


@router.get("/api/reference-prices")
async def references():
    return {"references": reference_prices(), "comparison_status": "currency_and_spec_review_required"}


@router.get("/api/prospects")
async def public_prospects():
    return await prospects()
