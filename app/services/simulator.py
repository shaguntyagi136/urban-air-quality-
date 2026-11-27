
from copy import deepcopy

from app.config import settings
from app.models.air_quality import NormalizedAQResponse
from app.models.profile import RoutineBlock, UserProfile
from app.models.simulation import (
    FeasibilityStatus,
    SimulationRequest,
    SimulationResponse,
)
from app.services.exposure_engine import compute_dei_for_blocks
from app.services.rules_engine import resolve_safety_mode


def _outdoor_minutes(blocks: list[RoutineBlock]) -> int:
    """Total outdoor or open-roadway exposure time in minutes."""
    hours = sum(
        b.duration_hours
        for b in blocks
        if b.microenvironment in (
            "outdoor_unmasked",
            "open_roadway",
            "outdoor_n95",
        )
    )
    return int(round(hours * 60))


def _commute_co2_kg(
    block: RoutineBlock,
    mode_override: str | None = None,
) -> float:
    """Compute commute CO2e in kg using configured emission factors."""
    mode = mode_override or block.commute_mode

    if not mode or block.commute_distance_km <= 0:
        return 0.0

    ef = settings.EMISSION_FACTORS.get(mode, 0.0)

    occupancy = (
        max(1, block.occupancy)
        if mode in ("petrol_sedan", "motorcycle")
        else 1
    )

    return (block.commute_distance_km * ef) / occupancy


def _is_high_pollution(aq: NormalizedAQResponse) -> bool:
    pm25 = (
        aq.pollutants.pm25.value
        if aq.pollutants.pm25
        and aq.pollutants.pm25.value is not None
        else 0.0
    )

    aqi_value = aq.aqi.local_value or 0

    return (
        aq.aqi.category in ("Poor", "Very Poor", "Severe")
        or aqi_value > 200
        or pm25 > 90.0
    )


def run_simulation(
    profile: UserProfile,
    aq: NormalizedAQResponse,
    req: SimulationRequest,
) -> SimulationResponse:
    """Simulate a routine change with health-first and CO2e guardrails."""

    safety_mode = resolve_safety_mode(aq, profile)

    baseline_dei = compute_dei_for_blocks(profile.routine_blocks, aq)
    baseline_out_min = _outdoor_minutes(profile.routine_blocks)

    # Do not simulate when air-quality data cannot be trusted.
    if safety_mode in ("STALE_REFUSAL", "UNAVAILABLE"):
        return SimulationResponse(
            user_id=profile.user_id,
            change_summary=f"Simulation withheld ({req.change_type})",
            feasibility_status="BLOCKED_UNSAFE",
            safety_reason=(
                "Air quality data is stale (>3 hours old) or unavailable; "
                "live routine safety cannot be verified."
            ),
            baseline_dei=baseline_dei,
            simulated_dei=baseline_dei,
            dei_delta=0.0,
            dei_delta_pct=0.0,
            baseline_outdoor_minutes=baseline_out_min,
            simulated_outdoor_minutes=baseline_out_min,
            outdoor_minutes_delta=0,
            co2_saved_kg=0.0,
            co2_note=(
                "Personal CO2e delta withheld until fresh air quality "
                "data is available."
            ),
        )

    sim_blocks = deepcopy(profile.routine_blocks)

    co2_saved_kg = 0.0
    feasibility: FeasibilityStatus = "RECOMMENDED"
    safety_reason = (
        "Routine change lowers personal exposure without breaching "
        "safety guardrails."
    )
    change_summary = req.change_type

    # Scenario 1: Change commute mode.
    if req.change_type == "change_commute_mode":
        target_mode = req.new_commute_mode or "metro"
        change_summary = f"Switch commute mode to {target_mode}"

        for block in sim_blocks:
            if block.activity_type == "commute":
                base_co2 = _commute_co2_kg(block)
                new_co2 = _commute_co2_kg(
                    block,
                    mode_override=target_mode,
                )

                co2_saved_kg += base_co2 - new_co2
                block.commute_mode = target_mode

                if target_mode == "metro":
                    block.microenvironment = "metro_ac"
                    block.intensity = "sedentary"

                elif target_mode == "wfh":
                    block.microenvironment = (
                        "indoor_hepa"
                        if profile.has_hepa_purifier
                        else "indoor_unfiltered"
                    )
                    block.intensity = "sedentary"
                    block.duration_hours = 0.0

                elif target_mode in ("walk", "cycle"):
                    block.microenvironment = "open_roadway"
                    block.intensity = (
                        "moderate" if target_mode == "walk" else "vigorous"
                    )

                    if _is_high_pollution(aq):
                        feasibility = "BLOCKED_UNSAFE"
                        safety_reason = (
                            f"BLOCKED_UNSAFE: Walking/cycling during "
                            f"{aq.aqi.category} air increases breathing "
                            "rate and particle inhalation more than "
                            "tailpipe CO2 savings justify."
                        )

    # Scenario 2: Add a 5 km outdoor walk.
    elif req.change_type == "walk_5km_test":
        change_summary = "Simulate 5 km outdoor walk (60 min)"

        sim_blocks.append(
            RoutineBlock(
                block_id="sim_walk_5km",
                label="5 km Outdoor Walk",
                start_hour=17,
                duration_hours=1.0,
                activity_type="exercise",
                intensity="moderate",
                microenvironment="outdoor_unmasked",
                commute_mode="walk",
                commute_distance_km=5.0,
                occupancy=1,
            )
        )

        if _is_high_pollution(aq):
            feasibility = "BLOCKED_UNSAFE"
            safety_reason = (
                f"BLOCKED_UNSAFE: Outdoor walking in {aq.aqi.category} "
                "conditions elevates respiratory intake and is blocked "
                "under health-first rules despite zero tailpipe emissions."
            )
        else:
            feasibility = "ALLOWED_WITH_CAUTION"
            safety_reason = (
                "Moderate outdoor walk is permissible; monitor symptoms "
                "if sensitive."
            )

    # Scenario 3: Move outdoor exercise indoors.
    elif req.change_type == "move_exercise_indoors":
        change_summary = "Move outdoor exercise indoors"

        for block in sim_blocks:
            if (
                block.activity_type == "exercise"
                and block.microenvironment in (
                    "outdoor_unmasked",
                    "open_roadway",
                )
            ):
                block.microenvironment = (
                    "indoor_hepa"
                    if profile.has_hepa_purifier
                    else "indoor_unfiltered"
                )

                if block.intensity == "vigorous":
                    block.intensity = "moderate"

        safety_reason = (
            "Moving exercise indoors removes high-ventilation outdoor "
            "particle exposure."
        )

    # Scenario 4: Work from home.
    elif req.change_type == "work_from_home":
        change_summary = "Work from home (skip commute)"

        for block in sim_blocks:
            if block.activity_type == "commute":
                co2_saved_kg += _commute_co2_kg(block)

                block.microenvironment = (
                    "indoor_hepa"
                    if profile.has_hepa_purifier
                    else "indoor_unfiltered"
                )
                block.intensity = "sedentary"

        safety_reason = (
            "Working from home eliminates roadway commute exposure "
            "and avoids trip emissions."
        )

    # Scenario 5: Add an N95 mask to outdoor blocks.
    elif req.change_type == "add_n95_mask":
        change_summary = "Add fitted N95 mask on outdoor/commute blocks"

        for block in sim_blocks:
            if block.microenvironment in (
                "outdoor_unmasked",
                "open_roadway",
            ):
                block.microenvironment = "outdoor_n95"

        feasibility = (
            "ALLOWED_WITH_CAUTION"
            if safety_mode == "SEVERE_LOCKDOWN"
            else "RECOMMENDED"
        )

        safety_reason = (
            "Fitted N95 lowers particle penetration (P=0.25) but does "
            "not filter gases (O3, CO, NO2) or override Severe Lockdown "
            "restrictions."
        )

    sim_dei = compute_dei_for_blocks(sim_blocks, aq)
    sim_out_min = _outdoor_minutes(sim_blocks)

    dei_delta = round(sim_dei - baseline_dei, 1)

    dei_delta_pct = (
        round(
            ((sim_dei - baseline_dei) / baseline_dei) * 100.0,
            1,
        )
        if baseline_dei > 0
        else 0.0
    )

    return SimulationResponse(
        user_id=profile.user_id,
        change_summary=change_summary,
        feasibility_status=feasibility,
        safety_reason=safety_reason,
        baseline_dei=baseline_dei,
        simulated_dei=sim_dei,
        dei_delta=dei_delta,
        dei_delta_pct=dei_delta_pct,
        baseline_outdoor_minutes=baseline_out_min,
        simulated_outdoor_minutes=sim_out_min,
        outdoor_minutes_delta=sim_out_min - baseline_out_min,
        co2_saved_kg=round(co2_saved_kg, 2),
        co2_note=(
            "Personal trip CO2e estimate (India GHG Program factors); "
            "reported separately from city AQI."
        ),
    )
