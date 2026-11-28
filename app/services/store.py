import json
from pathlib import Path
from typing import Optional
from app.config import settings
from app.models.profile import ProfileQuickCreate, RoutineBlock, UserProfile
from app.services.aq_provider import CITY_COORDS

FIXTURES_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "personas.json"


def _default_blocks_for_commute(commute_mode: str, city: str) -> list[RoutineBlock]:
    is_wfh = commute_mode == "wfh"
    is_roadway = commute_mode in ("motorcycle", "walk", "cycle")
    is_car = commute_mode == "petrol_sedan"
    is_metro = commute_mode == "metro"

    commute_block = RoutineBlock(
        block_id="user_commute",
        label=f"Daily Commute ({commute_mode})",
        start_hour=9,
        duration_hours=0.0 if is_wfh else 1.0,
        activity_type="commute",
        intensity="sedentary" if is_wfh or is_car or is_metro else "light_commute",
        microenvironment=(
            "indoor_unfiltered"
            if is_wfh
            else "open_roadway"
            if is_roadway
            else "car_ac_recirculate"
            if is_car
            else "metro_ac"
            if is_metro
            else "indoor_unfiltered"
        ),
        commute_mode=commute_mode,  # type: ignore[arg-type]
        commute_distance_km=0.0 if is_wfh else 15.0,
        occupancy=1,
    )

    return [
        RoutineBlock(
            block_id="user_sleep",
            label="Night Sleep",
            start_hour=0,
            duration_hours=8.0,
            activity_type="sleep",
            intensity="sleep",
            microenvironment="indoor_unfiltered",
        ),
        commute_block,
        RoutineBlock(
            block_id="user_daytime",
            label=f"Daytime Routine ({city})",
            start_hour=10,
            duration_hours=15.0,
            activity_type="indoor_work",
            intensity="sedentary",
            microenvironment="indoor_unfiltered",
        ),
    ]


class ProfileStore:
    def __init__(self) -> None:
        self._profiles: dict[str, UserProfile] = {}
        self._firestore = None
        self._load_personas()
        if settings.USE_FIRESTORE:
            self._init_firestore()

    def _init_firestore(self) -> None:
        try:
            from google.cloud import firestore  # type: ignore[import-not-found]
            self._firestore = firestore.Client()
        except Exception:
            self._firestore = None

    def _load_personas(self) -> None:
        with FIXTURES_PATH.open("r", encoding="utf-8") as f:
            raw_list = json.load(f)
        for item in raw_list:
            profile = UserProfile(**item)
            self._profiles[profile.user_id] = profile

    def list_personas(self) -> list[UserProfile]:
        return [
            p for uid, p in self._profiles.items() if uid in ("persona_rohan", "persona_sharma")
        ]

    def get_profile(self, user_id: str) -> Optional[UserProfile]:
        if user_id in self._profiles:
            return self._profiles[user_id]
        if self._firestore is not None:
            doc = self._firestore.collection("profiles").document(user_id).get()
            if doc.exists and doc.to_dict():
                prof = UserProfile(**doc.to_dict())
                self._profiles[user_id] = prof
                return prof
        return None

    def save_profile(self, profile: UserProfile) -> UserProfile:
        self._profiles[profile.user_id] = profile
        if self._firestore is not None:
            self._firestore.collection("profiles").document(profile.user_id).set(profile.model_dump())
        return profile

    def create_quick_profile(self, payload: ProfileQuickCreate) -> UserProfile:
        city_clean = payload.city.strip().title() or "Noida"
        preset = CITY_COORDS.get(city_clean.lower(), (28.5355, 77.3910, "noida_verypoor.json"))
        user_id = f"user_{payload.name.strip().lower().replace(' ', '_') or 'custom'}"
        has_hepa = payload.budget_tier == "device_enabled"

        profile = UserProfile(
            user_id=user_id,
            name=payload.name.strip() or "Citizen",
            persona_tag=f"{city_clean} · {payload.commute_mode}",
            city=city_clean,
            latitude=preset[0],
            longitude=preset[1],
            budget_tier=payload.budget_tier,
            has_hepa_purifier=has_hepa,
            has_indoor_sensor=False,
            vulnerable_members=payload.vulnerable_members,
            routine_blocks=_default_blocks_for_commute(payload.commute_mode, city_clean),
            cumulative_co2_saved_kg=0.0,
            completed_actions=[],
        )
        return self.save_profile(profile)

    def log_action(self, user_id: str, action_code: str, co2_credit_kg: float = 0.0) -> Optional[UserProfile]:
        profile = self.get_profile(user_id)
        if not profile:
            return None
        if action_code not in profile.completed_actions:
            profile.completed_actions.append(action_code)
        if co2_credit_kg > 0:
            profile.cumulative_co2_saved_kg = round(profile.cumulative_co2_saved_kg + co2_credit_kg, 2)
        return self.save_profile(profile)


store = ProfileStore()