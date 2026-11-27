from typing import Literal, Optional
from pydantic import BaseModel, Field


DataSource = Literal["LIVE_GOOGLE", "LIVE_OPENAQ", "SIMULATED"]
DataStatus = Literal["FRESH", "SIMULATED", "STALE", "UNAVAILABLE"]
SafetyMode = Literal[
    "NORMAL",
    "VULNERABLE_ALERT",
    "SEVERE_LOCKDOWN",
    "STALE_REFUSAL",
    "UNAVAILABLE",
]
CPCBCategory = Literal[
    "Good",
    "Satisfactory",
    "Moderate",
    "Poor",
    "Very Poor",
    "Severe",
    "Unknown",
]


class LocationInfo(BaseModel):
    city: str
    latitude: float
    longitude: float


class AQIInfo(BaseModel):
    local_value: Optional[int] = None
    local_scale: str = "INDIA_CPCB"
    universal_value: Optional[int] = None
    dominant_pollutant: str = "PM2.5"
    category: CPCBCategory = "Unknown"


class PollutantReading(BaseModel):
    value: Optional[float] = None
    unit: str


class PollutantsMap(BaseModel):
    pm25: Optional[PollutantReading] = None
    pm10: Optional[PollutantReading] = None
    no2: Optional[PollutantReading] = None
    o3: Optional[PollutantReading] = None
    co: Optional[PollutantReading] = None
    so2: Optional[PollutantReading] = None


class HourlyForecastPoint(BaseModel):
    hour_label: str  # e.g., "06:00", "14:00"
    timestamp: str
    pm25: float
    aqi_category: CPCBCategory


class NormalizedAQResponse(BaseModel):
    source: DataSource
    location: LocationInfo
    timestamp: str
    age_minutes: int = 0
    aqi: AQIInfo
    pollutants: PollutantsMap
    hourly_forecast: list[HourlyForecastPoint] = Field(default_factory=list)
    data_status: DataStatus
    safety_mode: SafetyMode = "NORMAL"