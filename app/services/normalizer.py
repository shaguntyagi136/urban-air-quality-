from datetime import datetime, timezone
from typing import Any, Optional
from app.config import settings
from app.models.air_quality import (
    AQIInfo,
    CPCBCategory,
    DataSource,
    DataStatus,
    HourlyForecastPoint,
    LocationInfo,
    NormalizedAQResponse,
    PollutantReading,
    PollutantsMap,
    SafetyMode,
)
from app.services.rules_engine import derive_cpcb_category_from_pm25


def compute_age_minutes(timestamp_str: Optional[str]) -> int:
    """Compute reading age in minutes from ISO timestamp; default to 0 if unparseable."""
    if not timestamp_str:
        return 0
    try:
        cleaned = timestamp_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = datetime.now(timezone.utc) - dt
        return max(0, int(delta.total_seconds() // 60))
    except ValueError:
        return 0


def evaluate_data_status(source: DataSource, age_minutes: int, has_pm25: bool) -> DataStatus:
    """Determine freshness/availability status."""
    if not has_pm25:
        return "UNAVAILABLE"
    if age_minutes > settings.FRESHNESS_THRESHOLD_MINUTES:
        return "STALE"
    if source == "SIMULATED":
        return "SIMULATED"
    return "FRESH"


def _initial_safety_mode(data_status: DataStatus, category: CPCBCategory, pm25_val: Optional[float]) -> SafetyMode:
    if data_status == "UNAVAILABLE":
        return "UNAVAILABLE"
    if data_status == "STALE":
        return "STALE_REFUSAL"
    if category == "Severe" or (pm25_val is not None and pm25_val > 250.0):
        return "SEVERE_LOCKDOWN"
    return "NORMAL"


def normalize_fixture_payload(raw: dict[str, Any], city_override: Optional[str] = None) -> NormalizedAQResponse:
    """Normalize a local JSON fixture into NormalizedAQResponse."""
    loc_raw = raw.get("location", {})
    city = city_override or loc_raw.get("city", "Unknown")
    location = LocationInfo(
        city=city,
        latitude=float(loc_raw.get("latitude", 28.6139)),
        longitude=float(loc_raw.get("longitude", 77.2090)),
    )

    poll_raw = raw.get("pollutants", {})
    pollutants = PollutantsMap(
        pm25=PollutantReading(**poll_raw["pm25"]) if poll_raw.get("pm25") else None,
        pm10=PollutantReading(**poll_raw["pm10"]) if poll_raw.get("pm10") else None,
        no2=PollutantReading(**poll_raw["no2"]) if poll_raw.get("no2") else None,
        o3=PollutantReading(**poll_raw["o3"]) if poll_raw.get("o3") else None,
        co=PollutantReading(**poll_raw["co"]) if poll_raw.get("co") else None,
        so2=PollutantReading(**poll_raw["so2"]) if poll_raw.get("so2") else None,
    )

    pm25_val = pollutants.pm25.value if (pollutants.pm25 and pollutants.pm25.value is not None) else None
    source: DataSource = raw.get("source", "SIMULATED")
    timestamp = raw.get("timestamp", datetime.now(timezone.utc).isoformat())
    age_minutes = int(raw.get("age_minutes", compute_age_minutes(timestamp)))
    data_status = evaluate_data_status(source, age_minutes, pm25_val is not None)

    aqi_raw = raw.get("aqi", {})
    category: CPCBCategory = aqi_raw.get("category") or derive_cpcb_category_from_pm25(pm25_val)
    aqi = AQIInfo(
        local_value=aqi_raw.get("local_value"),
        local_scale=aqi_raw.get("local_scale", "INDIA_CPCB"),
        universal_value=aqi_raw.get("universal_value"),
        dominant_pollutant=aqi_raw.get("dominant_pollutant", "PM2.5"),
        category=category,
    )

    forecast = [HourlyForecastPoint(**pt) for pt in raw.get("hourly_forecast", [])]
    safety_mode = raw.get("safety_mode") or _initial_safety_mode(data_status, category, pm25_val)

    return NormalizedAQResponse(
        source=source,
        location=location,
        timestamp=timestamp,
        age_minutes=age_minutes,
        aqi=aqi,
        pollutants=pollutants,
        hourly_forecast=forecast,
        data_status=data_status,
        safety_mode=safety_mode,
    )


def normalize_google_aq_payload(
    raw: dict[str, Any],
    city: str,
    lat: float,
    lon: float,
) -> Optional[NormalizedAQResponse]:
    """Map Google Air Quality currentConditions response; never equate UAQI with India CPCB AQI."""
    indexes = raw.get("indexes", [])
    cpcb_val: Optional[int] = None
    uaqi_val: Optional[int] = None
    dominant = "PM2.5"

    for idx in indexes:
        code = idx.get("code", "")
        if code == "ind_cpcb":
            cpcb_val = idx.get("aqi")
            if idx.get("dominantPollutant"):
                dominant = idx["dominantPollutant"].upper()
        elif code == "uaqi":
            uaqi_val = idx.get("aqi")
            if cpcb_val is None and idx.get("dominantPollutant"):
                dominant = idx["dominantPollutant"].upper()

    pm25_val: Optional[float] = None
    pm10_val: Optional[float] = None
    no2_val: Optional[float] = None
    o3_val: Optional[float] = None

    for pol in raw.get("pollutants", []):
        code = pol.get("code", "").lower()
        conc = pol.get("concentration", {})
        val = conc.get("value")
        unit = conc.get("units", "MICROGRAMS_PER_CUBIC_METER")
        norm_unit = "ug/m3" if "MICROGRAMS" in unit else "ppb"
        if code == "pm25" and val is not None:
            pm25_val = float(val)
        elif code == "pm10" and val is not None:
            pm10_val = float(val)
        elif code == "no2" and val is not None:
            no2_val = float(val)
        elif code == "o3" and val is not None:
            o3_val = float(val)

    if pm25_val is None:
        return None

    timestamp = raw.get("dateTime") or datetime.now(timezone.utc).isoformat()
    age_minutes = compute_age_minutes(timestamp)
    data_status = evaluate_data_status("LIVE_GOOGLE", age_minutes, True)
    category = derive_cpcb_category_from_pm25(pm25_val)

    return NormalizedAQResponse(
        source="LIVE_GOOGLE",
        location=LocationInfo(city=city, latitude=lat, longitude=lon),
        timestamp=timestamp,
        age_minutes=age_minutes,
        aqi=AQIInfo(
            local_value=cpcb_val,
            local_scale="INDIA_CPCB",
            universal_value=uaqi_val,
            dominant_pollutant=dominant.replace("PM25", "PM2.5"),
            category=category,
        ),
        pollutants=PollutantsMap(
            pm25=PollutantReading(value=pm25_val, unit="ug/m3"),
            pm10=PollutantReading(value=pm10_val, unit="ug/m3") if pm10_val is not None else None,
            no2=PollutantReading(value=no2_val, unit="ppb") if no2_val is not None else None,
            o3=PollutantReading(value=o3_val, unit="ppb") if o3_val is not None else None,
        ),
        hourly_forecast=[],
        data_status=data_status,
        safety_mode=_initial_safety_mode(data_status, category, pm25_val),
    )


def normalize_openaq_payload(
    measurements: list[dict[str, Any]],
    city: str,
    lat: float,
    lon: float,
) -> Optional[NormalizedAQResponse]:
    """Map OpenAQ v3 latest measurements into NormalizedAQResponse."""
    pm25_val: Optional[float] = None
    pm10_val: Optional[float] = None
    latest_ts: Optional[str] = None

    for item in measurements:
        param = (item.get("parameter") or {}).get("name", "").lower()
        val = item.get("value")
        dt = ((item.get("period") or {}).get("datetimeTo") or {}).get("utc")
        if dt and (latest_ts is None or dt > latest_ts):
            latest_ts = dt
        if param == "pm25" and val is not None:
            pm25_val = float(val)
        elif param == "pm10" and val is not None:
            pm10_val = float(val)

    if pm25_val is None:
        return None

    timestamp = latest_ts or datetime.now(timezone.utc).isoformat()
    age_minutes = compute_age_minutes(timestamp)
    data_status = evaluate_data_status("LIVE_OPENAQ", age_minutes, True)
    category = derive_cpcb_category_from_pm25(pm25_val)

    return NormalizedAQResponse(
        source="LIVE_OPENAQ",
        location=LocationInfo(city=city, latitude=lat, longitude=lon),
        timestamp=timestamp,
        age_minutes=age_minutes,
        aqi=AQIInfo(
            local_value=None,
            local_scale="INDIA_CPCB",
            universal_value=None,
            dominant_pollutant="PM2.5",
            category=category,
        ),
        pollutants=PollutantsMap(
            pm25=PollutantReading(value=pm25_val, unit="ug/m3"),
            pm10=PollutantReading(value=pm10_val, unit="ug/m3") if pm10_val is not None else None,
        ),
        hourly_forecast=[],
        data_status=data_status,
        safety_mode=_initial_safety_mode(data_status, category, pm25_val),
    )