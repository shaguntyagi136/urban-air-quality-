from typing import Literal
from pydantic import BaseModel
from app.models.air_quality import CPCBCategory, DataSource, DataStatus, SafetyMode
from app.models.profile import BudgetTier


class RecommendationItem(BaseModel):
    action_code: str
    time_of_day: Literal["Morning", "Afternoon", "Evening", "All Day"]
    title: str
    rationale: str
    tier: BudgetTier
    limitation_note: str
    estimated_dei_reduction_pct: float = 0.0


class VentilationWindow(BaseModel):
    recommended: bool
    window_label: str
    expected_pm25: float
    duration_minutes: int
    guidance: str


class DailyPlanResponse(BaseModel):
    user_id: str
    city: str
    data_source: DataSource
    data_status: DataStatus
    safety_mode: SafetyMode
    aqi_category: CPCBCategory
    dominant_pollutant: str
    pm25_current: float
    baseline_dei: float
    optimised_dei: float
    dei_reduction_pct: float
    who_multiple_baseline: float
    who_multiple_optimised: float
    indoor_air_disclaimer: str
    ventilation_window: VentilationWindow
    recommendations: list[RecommendationItem]