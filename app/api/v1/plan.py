from typing import Literal, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from app.models.decision import DailyPlanResponse
from app.services.aq_provider import get_air_quality
from app.services.exposure_engine import evaluate_exposure
from app.services.rules_engine import (
    build_recommendations,
    find_ventilation_window,
    resolve_safety_mode,
)
from app.services.store import store

router = APIRouter()


class PlanRequest(BaseModel):
    user_id: str = "persona_rohan"
    city_override: Optional[str] = None
    mode: Literal["auto", "simulated"] = "auto"


class ActionLogRequest(BaseModel):
    user_id: str
    action_code: str
    co2_credit_kg: float = 0.0


@router.post("/plan", response_model=DailyPlanResponse)
async def build_daily_plan(req: PlanRequest) -> DailyPlanResponse:
    profile = store.get_profile(req.user_id)
    if not profile:
        raise HTTPException(status_code=404, detail="User profile not found")

    target_city = req.city_override or profile.city
    aq = await get_air_quality(city=target_city, mode=req.mode)
    safety_mode = resolve_safety_mode(aq, profile)
    aq.safety_mode = safety_mode

    exposure = evaluate_exposure(profile, aq)
    ventilation = find_ventilation_window(aq, safety_mode)
    recommendations = build_recommendations(profile, aq, safety_mode)

    indoor_disclaimer = (
        "Measured indoor sensor active."
        if profile.has_indoor_sensor
        else "Modelled indoor air estimate (no indoor sensor connected; based on infiltration and filtration settings)."
    )
    pm25_val = aq.pollutants.pm25.value if (aq.pollutants.pm25 and aq.pollutants.pm25.value is not None) else 0.0

    return DailyPlanResponse(
        user_id=profile.user_id,
        city=aq.location.city,
        data_source=aq.source,
        data_status=aq.data_status,
        safety_mode=safety_mode,
        aqi_category=aq.aqi.category,
        dominant_pollutant=aq.aqi.dominant_pollutant,
        pm25_current=pm25_val,
        baseline_dei=exposure["baseline_dei"],
        optimised_dei=exposure["optimised_dei"],
        dei_reduction_pct=exposure["dei_reduction_pct"],
        who_multiple_baseline=exposure["who_multiple_baseline"],
        who_multiple_optimised=exposure["who_multiple_optimised"],
        indoor_air_disclaimer=indoor_disclaimer,
        ventilation_window=ventilation,
        recommendations=recommendations,
    )


@router.post("/plan/complete-action")
def complete_action(req: ActionLogRequest) -> dict:
    updated = store.log_action(req.user_id, req.action_code, req.co2_credit_kg)
    if not updated:
        raise HTTPException(status_code=404, detail="User profile not found")
    return {
        "user_id": updated.user_id,
        "completed_actions": updated.completed_actions,
        "cumulative_co2_saved_kg": updated.cumulative_co2_saved_kg,
    }