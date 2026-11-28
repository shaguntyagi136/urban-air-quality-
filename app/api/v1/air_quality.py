from typing import Literal, Optional
from fastapi import APIRouter, Query
from app.models.air_quality import NormalizedAQResponse
from app.services.aq_provider import get_air_quality

router = APIRouter()


@router.get("/air-quality", response_model=NormalizedAQResponse)
async def fetch_air_quality(
    city: str = Query(default="Noida"),
    lat: Optional[float] = Query(default=None),
    lon: Optional[float] = Query(default=None),
    mode: Literal["auto", "simulated"] = Query(default="auto"),
) -> NormalizedAQResponse:
    return await get_air_quality(city=city, lat=lat, lon=lon, mode=mode)