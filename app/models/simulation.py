from typing import Literal, Optional
from pydantic import BaseModel
from app.models.profile import CommuteMode, Microenvironment


SimulationChangeType = Literal[
    "change_commute_mode",
    "move_exercise_indoors",
    "work_from_home",
    "add_n95_mask",
    "walk_5km_test",
]

FeasibilityStatus = Literal["RECOMMENDED", "ALLOWED_WITH_CAUTION", "BLOCKED_UNSAFE"]


class SimulationRequest(BaseModel):
    user_id: str
    change_type: SimulationChangeType
    target_block_id: Optional[str] = None
    new_commute_mode: Optional[CommuteMode] = None
    new_microenvironment: Optional[Microenvironment] = None
    city_override: Optional[str] = None
    mode: Literal["auto", "simulated"] = "auto"


class SimulationResponse(BaseModel):
    user_id: str
    change_summary: str
    feasibility_status: FeasibilityStatus
    safety_reason: str
    baseline_dei: float
    simulated_dei: float
    dei_delta: float
    dei_delta_pct: float
    baseline_outdoor_minutes: int
    simulated_outdoor_minutes: int
    outdoor_minutes_delta: int
    co2_saved_kg: float
    co2_note: str