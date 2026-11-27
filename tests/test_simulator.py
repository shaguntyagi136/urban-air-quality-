
import json
from pathlib import Path

from app.models.air_quality import NormalizedAQResponse
from app.models.profile import UserProfile
from app.models.simulation import SimulationRequest
from app.services.simulator import run_simulation


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "app" / "fixtures"


def find_profiles(data):
    found = []

    if isinstance(data, dict):
        if "user_id" in data and "routine_blocks" in data:
            try:
                found.append(UserProfile.model_validate(data))
            except Exception:
                pass

        for value in data.values():
            found.extend(find_profiles(value))

    elif isinstance(data, list):
        for value in data:
            found.extend(find_profiles(value))

    return found


def load_profile():
    path = FIXTURES / "personas.json"

    with path.open(encoding="utf-8") as file:
        data = json.load(file)

    profiles = find_profiles(data)

    for profile in profiles:
        if profile.name.lower() == "rohan":
            return profile

    for profile in profiles:
        if any(b.activity_type == "commute" for b in profile.routine_blocks):
            return profile

    raise RuntimeError("No suitable profile found in personas.json")


def load_aq():
    path = FIXTURES / "noida_verypoor.json"

    with path.open(encoding="utf-8") as file:
        data = json.load(file)

    return NormalizedAQResponse.model_validate(data)


def main():
    profile = load_profile()
    aq = load_aq()

    print(f"\nPROFILE: {profile.name}")
    print(f"CITY: {profile.city}")
    print(f"AQI CATEGORY: {aq.aqi.category}")

    scenarios = [
        {"change_type": "change_commute_mode", "new_commute_mode": "metro"},
        {"change_type": "walk_5km_test"},
        {"change_type": "move_exercise_indoors"},
        {"change_type": "work_from_home"},
        {"change_type": "add_n95_mask"},
    ]

    results = []

    for scenario in scenarios:
        request = SimulationRequest.model_validate({
    "user_id": profile.user_id,
    **scenario
})
        result = run_simulation(profile, aq, request)
        results.append(result)

        print("\n" + "=" * 45)
        print(f"CHANGE: {result.change_summary}")
        print(f"FEASIBILITY: {result.feasibility_status}")
        print(f"SAFETY: {result.safety_reason}")
        print(f"BASELINE DEI: {result.baseline_dei}")
        print(f"SIMULATED DEI: {result.simulated_dei}")
        print(f"DEI DELTA: {result.dei_delta}")
        print(f"DEI DELTA %: {result.dei_delta_pct}%")
        print(
            f"OUTDOOR MINUTES: {result.baseline_outdoor_minutes} "
            f"-> {result.simulated_outdoor_minutes}"
        )
        print(f"OUTDOOR DELTA: {result.outdoor_minutes_delta}")
        print(f"CO2 SAVED: {result.co2_saved_kg} kg")

        assert result.user_id == profile.user_id
        assert result.baseline_dei >= 0
        assert result.simulated_dei >= 0
        assert result.baseline_outdoor_minutes >= 0
        assert result.simulated_outdoor_minutes >= 0

    walk_result = next(
        r for r in results
        if r.change_summary == "Simulate 5 km outdoor walk (60 min)"
    )

    assert walk_result.feasibility_status == "BLOCKED_UNSAFE", (
        "Expected outdoor walking to be blocked under high pollution."
    )

    assert len(results) == 5

    print("\n" + "=" * 45)
    print("ALL FIVE SIMULATION SCENARIOS PASSED!")
    print("=" * 45)


if __name__ == "__main__":
    main()
