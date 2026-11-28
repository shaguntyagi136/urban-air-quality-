import json
import time
from pathlib import Path
from typing import Any, Literal, Optional
import httpx
from app.config import settings
from app.models.air_quality import LocationInfo, NormalizedAQResponse, PollutantsMap
from app.services.normalizer import (
    normalize_fixture_payload,
    normalize_google_aq_payload,
    normalize_openaq_payload,
)

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"

CITY_COORDS: dict[str, tuple[float, float, str]] = {
    "delhi": (28.6139, 77.2090, "delhi_severe.json"),
    "noida": (28.5355, 77.3910, "noida_verypoor.json"),
    "bengaluru": (12.9716, 77.5946, "bengaluru_mod.json"),
    "bangalore": (12.9716, 77.5946, "bengaluru_mod.json"),
}

_CACHE: dict[str, tuple[float, NormalizedAQResponse]] = {}


def load_fixture_by_name(filename: str, city_override: Optional[str] = None) -> NormalizedAQResponse:
    path = FIXTURES_DIR / filename
    with path.open("r", encoding="utf-8") as f:
        raw = json.load(f)
    return normalize_fixture_payload(raw, city_override=city_override)


def resolve_fixture_for_city(city: str) -> NormalizedAQResponse:
    key = city.strip().lower()
    if key in CITY_COORDS:
        _, _, fname = CITY_COORDS[key]
        return load_fixture_by_name(fname, city_override=city.strip().title())
    # Default fallback fixture when city is not in preset map
    return load_fixture_by_name("noida_verypoor.json", city_override=city.strip().title() or "Noida")


async def _fetch_google_aq(lat: float, lon: float, city: str) -> Optional[NormalizedAQResponse]:
    if not settings.GOOGLE_AQ_API_KEY:
        return None
    url = f"https://airquality.googleapis.com/v1/currentConditions:lookup?key={settings.GOOGLE_AQ_API_KEY}"
    payload: dict[str, Any] = {
        "location": {"latitude": lat, "longitude": lon},
        "extraComputations": ["HEALTH_RECOMMENDATIONS", "POLLUTANT_ADDITIONAL_INFO"],
        "universalAqi": True,
        "customLocalAqis": [{"regionCode": "IN", "aqScale": "ind_cpcb"}],
    }
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code != 200:
                return None
            return normalize_google_aq_payload(resp.json(), city=city, lat=lat, lon=lon)
    except httpx.HTTPError:
        return None


async def _fetch_openaq(lat: float, lon: float, city: str) -> Optional[NormalizedAQResponse]:
    headers: dict[str, str] = {}
    if settings.OPENAQ_API_KEY:
        headers["X-API-Key"] = settings.OPENAQ_API_KEY

    url = "https://api.openaq.org/v3/locations"
    params = {"coordinates": f"{lat},{lon}", "radius": 15000, "limit": 1}
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            loc_resp = await client.get(url, params=params, headers=headers)
            if loc_resp.status_code != 200:
                return None
            results = loc_resp.json().get("results", [])
            if not results:
                return None
            loc_id = results[0].get("id")
            if not loc_id:
                return None
            latest_resp = await client.get(f"https://api.openaq.org/v3/locations/{loc_id}/latest", headers=headers)
            if latest_resp.status_code != 200:
                return None
            items = latest_resp.json().get("results", [])
            return normalize_openaq_payload(items, city=city, lat=lat, lon=lon)
    except httpx.HTTPError:
        return None


async def get_air_quality(
    city: str = "Noida",
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    mode: Literal["auto", "simulated"] = "auto",
) -> NormalizedAQResponse:
    """Waterfall: Google AQ -> OpenAQ v3 -> Local JSON Fixture, with 15-min TTL cache and UNAVAILABLE guard."""
    city_clean = (city or "Noida").strip().title()
    preset = CITY_COORDS.get(city_clean.lower())
    resolved_lat = lat if lat is not None else (preset[0] if preset else 28.5355)
    resolved_lon = lon if lon is not None else (preset[1] if preset else 77.3910)

    if mode == "simulated":
        return resolve_fixture_for_city(city_clean)

    cache_key = f"{city_clean.lower()}:{round(resolved_lat, 3)}:{round(resolved_lon, 3)}"
    now = time.time()
    cached = _CACHE.get(cache_key)
    if cached and (now - cached[0]) < settings.AQ_CACHE_TTL_SECONDS:
        return cached[1]

    google_res = await _fetch_google_aq(resolved_lat, resolved_lon, city_clean)
    if google_res is not None:
        _CACHE[cache_key] = (now, google_res)
        return google_res

    openaq_res = await _fetch_openaq(resolved_lat, resolved_lon, city_clean)
    if openaq_res is not None:
        _CACHE[cache_key] = (now, openaq_res)
        return openaq_res

    # Fallback to local fixture in SIMULATED mode so demo remains resilient when external APIs are offline
    if preset or settings.GOOGLE_AQ_API_KEY == "":
        sim_res = resolve_fixture_for_city(city_clean)
        _CACHE[cache_key] = (now, sim_res)
        return sim_res

    # Explicit UNAVAILABLE response if live keys are set but all live providers failed without preset fixture
    return NormalizedAQResponse(
        source="LIVE_GOOGLE",
        location=LocationInfo(city=city_clean, latitude=resolved_lat, longitude=resolved_lon),
        timestamp="",
        age_minutes=0,
        aqi={"local_value": None, "local_scale": "INDIA_CPCB", "universal_value": None, "dominant_pollutant": "PM2.5", "category": "Unknown"},
        pollutants=PollutantsMap(),
        hourly_forecast=[],
        data_status="UNAVAILABLE",
        safety_mode="UNAVAILABLE",
    )