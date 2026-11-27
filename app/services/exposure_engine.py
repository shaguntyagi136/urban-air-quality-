
from typing import Optional

from app.config import settings
from app.models.air_quality import NormalizedAQResponse
from app.models.profile import RoutineBlock, UserProfile


def _block_pm25(block: RoutineBlock, aq: NormalizedAQResponse) -> float:
    """Resolve hourly forecast PM2.5 matching start_hour if available, else current PM2.5."""
    fallback = (
        aq.pollutants.pm25.value
        if aq.pollutants.pm25 and aq.pollutants.pm25.value is not None
        else 0.0
    )

    if not aq.hourly_forecast:
        return fallback

    target_prefix = f"{block.start_hour:02d}:00"

    for point in aq.hourly_forecast:
        if point.hour_label == target_prefix:
            return point.pm25

    return fallback


def compute_dei_for_blocks(
    blocks: list[RoutineBlock],
    aq: NormalizedAQResponse,
    ir_overrides: Optional[dict[str, float]] = None,
    penetration_overrides: Optional[dict[str, float]] = None,
) -> float:
    """Compute DEI_PM25 = sum(C_i * t_i * IR_i * P_i) in ug*h/m3."""
    ir_overrides = ir_overrides or {}
    penetration_overrides = penetration_overrides or {}

    total = 0.0

    for block in blocks:
        c_i = _block_pm25(block, aq)
        t_i = block.duration_hours

        ir_i = ir_overrides.get(
            block.block_id,
            settings.IR_MULTIPLIERS.get(block.intensity, 1.0),
        )

        p_i = penetration_overrides.get(
            block.block_id,
            settings.PENETRATION_FACTORS.get(
                block.microenvironment, 0.70
            ),
        )

        total += c_i * t_i * ir_i * p_i

    return round(total, 1)


def compute_optimised_dei(
    profile: UserProfile,
    aq: NormalizedAQResponse,
    baseline_dei: float,
) -> float:
    """Compute realistic optimised DEI by shifting outdoor/commute/exercise blocks to safer microenvironments."""
    pen_overrides: dict[str, float] = {}
    ir_overrides: dict[str, float] = {}

    for block in profile.routine_blocks:

        if (
            block.activity_type == "exercise"
            and block.microenvironment in ("outdoor_unmasked", "open_roadway")
        ):
            # Move outdoor exercise indoors.
            pen_overrides[block.block_id] = (
                settings.PENETRATION_FACTORS["indoor_hepa"]
                if profile.has_hepa_purifier
                else settings.PENETRATION_FACTORS["indoor_unfiltered"]
            )

            if block.intensity == "vigorous":
                ir_overrides[block.block_id] = settings.IR_MULTIPLIERS["moderate"]

        elif block.activity_type == "commute":
            if block.microenvironment == "open_roadway":
                pen_overrides[block.block_id] = (
                    settings.PENETRATION_FACTORS["metro_ac"]
                )
                ir_overrides[block.block_id] = (
                    settings.IR_MULTIPLIERS["sedentary"]
                )

        elif (
            block.activity_type in ("sleep", "indoor_home")
            and profile.has_hepa_purifier
        ):
            pen_overrides[block.block_id] = (
                settings.PENETRATION_FACTORS["indoor_hepa"]
            )

    opt = compute_dei_for_blocks(
        profile.routine_blocks,
        aq,
        ir_overrides=ir_overrides,
        penetration_overrides=pen_overrides,
    )

    return min(opt, baseline_dei)


def evaluate_exposure(
    profile: UserProfile,
    aq: NormalizedAQResponse,
) -> dict:
    """Return baseline DEI, optimised DEI, % reduction, and WHO 24h reference multiples."""
    baseline = compute_dei_for_blocks(profile.routine_blocks, aq)

    optimised = compute_optimised_dei(
        profile,
        aq,
        baseline,
    )

    reduction_pct = (
        round(((baseline - optimised) / baseline) * 100.0, 1)
        if baseline > 0
        else 0.0
    )

    who_ref = settings.WHO_24H_DEI_REFERENCE

    return {
        "baseline_dei": baseline,
        "optimised_dei": optimised,
        "dei_reduction_pct": max(0.0, reduction_pct),
        "who_multiple_baseline": (
            round(baseline / who_ref, 1) if who_ref > 0 else 0.0
        ),
        "who_multiple_optimised": (
            round(optimised / who_ref, 1) if who_ref > 0 else 0.0
        ),
    }
