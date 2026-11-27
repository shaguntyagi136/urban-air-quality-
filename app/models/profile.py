from typing import Literal, Optional
from pydantic import BaseModel, Field


BudgetTier = Literal["zero_cost", "low_cost", "device_enabled"]
CommuteMode = Literal[
    "motorcycle",
    "petrol_sedan",
    "bus",
    "metro",
    "walk",
    "cycle",
    "wfh",
]
ActivityIntensity = Literal[
    "sedentary",
    "sleep",
    "light_commute",
    "moderate",
    "vigorous",
]
Microenvironment = Literal[
    "open_roadway",
    "outdoor_unmasked",
    "indoor_unfiltered",
    "car_ac_recirculate",
    "metro_ac",
    "outdoor_n95",
    "indoor_hepa",
]


class RoutineBlock(BaseModel):
    block_id: str
    label: str
    start_hour: int = Field(ge=0, le=23)
    duration_hours: float = Field(gt=0, le=24)
    activity_type: Literal["sleep", "indoor_home", "indoor_work", "commute", "exercise"]
    intensity: ActivityIntensity
    microenvironment: Microenvironment
    commute_mode: Optional[CommuteMode] = None
    commute_distance_km: float = 0.0
    occupancy: int = 1


class UserProfile(BaseModel):
    user_id: str
    name: str
    persona_tag: Optional[str] = None
    city: str
    latitude: float
    longitude: float
    budget_tier: BudgetTier = "zero_cost"
    has_hepa_purifier: bool = False
    has_indoor_sensor: bool = False
    vulnerable_members: list[str] = Field(default_factory=list)
    routine_blocks: list[RoutineBlock]
    cumulative_co2_saved_kg: float = 0.0
    completed_actions: list[str] = Field(default_factory=list)


class ProfileQuickCreate(BaseModel):
    name: str = "Citizen"
    city: str
    commute_mode: CommuteMode
    vulnerable_members: list[str] = Field(default_factory=list)
    budget_tier: BudgetTier = "zero_cost"