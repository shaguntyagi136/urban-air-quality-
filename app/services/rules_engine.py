
from typing import Optional

from app.models.air_quality import (
    CPCBCategory,
    NormalizedAQResponse,
    SafetyMode,
)
from app.models.decision import RecommendationItem, VentilationWindow
from app.models.profile import UserProfile


def derive_cpcb_category_from_pm25(
    pm25: Optional[float],
) -> CPCBCategory:
    """Derive CPCB category from 24-hr PM2.5 breakpoint when local_value is absent."""

    if pm25 is None:
        return "Unknown"

    if pm25 <= 30:
        return "Good"
    if pm25 <= 60:
        return "Satisfactory"
    if pm25 <= 90:
        return "Moderate"
    if pm25 <= 120:
        return "Poor"
    if pm25 <= 250:
        return "Very Poor"

    return "Severe"


def resolve_safety_mode(
    aq: NormalizedAQResponse,
    profile: UserProfile,
) -> SafetyMode:
    """Enforce Safety Matrix priority order."""

    if aq.data_status == "UNAVAILABLE":
        return "UNAVAILABLE"

    if aq.data_status == "STALE":
        return "STALE_REFUSAL"

    pm25 = (
        aq.pollutants.pm25.value
        if aq.pollutants.pm25 and aq.pollutants.pm25.value is not None
        else 0.0
    )

    aqi_val = aq.aqi.local_value or 0

    if (
        aq.aqi.category == "Severe"
        or aqi_val > 400
        or pm25 > 250.0
    ):
        return "SEVERE_LOCKDOWN"

    if (
        profile.vulnerable_members
        and (
            aq.aqi.category in ("Very Poor", "Severe")
            or aqi_val > 300
            or pm25 > 120.0
        )
    ):
        return "VULNERABLE_ALERT"

    return "NORMAL"


def find_ventilation_window(
    aq: NormalizedAQResponse,
    safety_mode: SafetyMode,
) -> VentilationWindow:
    """Identify cleanest forecast hour for brief cross-ventilation."""

    if safety_mode in (
        "SEVERE_LOCKDOWN",
        "STALE_REFUSAL",
        "UNAVAILABLE",
    ):
        return VentilationWindow(
            recommended=False,
            window_label="Not Recommended",
            expected_pm25=(
                aq.pollutants.pm25.value
                if aq.pollutants.pm25 and aq.pollutants.pm25.value
                else 0.0
            ),
            duration_minutes=0,
            guidance=(
                "Keep windows and doors sealed; avoid outdoor air "
                "intake until levels improve or fresh data arrives."
            ),
        )

    if aq.hourly_forecast:
        best = min(
            aq.hourly_forecast,
            key=lambda point: point.pm25,
        )

        if best.pm25 <= 120.0:
            return VentilationWindow(
                recommended=True,
                window_label=best.hour_label,
                expected_pm25=best.pm25,
                duration_minutes=15,
                guidance=(
                    f"Brief 15-minute cross-ventilation around "
                    f"{best.hour_label} (lowest forecast PM2.5: "
                    f"{best.pm25} ug/m3), then seal gaps."
                ),
            )

    current_pm25 = (
        aq.pollutants.pm25.value
        if aq.pollutants.pm25 and aq.pollutants.pm25.value
        else 0.0
    )

    return VentilationWindow(
        recommended=False,
        window_label="Hold Off Today",
        expected_pm25=current_pm25,
        duration_minutes=0,
        guidance=(
            "Outdoor PM2.5 remains elevated across forecast hours; "
            "keep indoor infiltration low."
        ),
    )


def build_recommendations(
    profile: UserProfile,
    aq: NormalizedAQResponse,
    safety_mode: SafetyMode,
) -> list[RecommendationItem]:
    """Generate prioritised, pollutant-aware, budget-tiered recommendations."""

    dominant = aq.aqi.dominant_pollutant.upper()
    recs: list[RecommendationItem] = []

    # 1. Stale or unavailable data.
    if safety_mode in ("STALE_REFUSAL", "UNAVAILABLE"):
        return [
            RecommendationItem(
                action_code="VERIFY_SENSOR_DATA",
                time_of_day="All Day",
                title="Refresh Air Quality Data Before Outdoor Plans",
                rationale=(
                    "Current air quality data is stale (>3 hours old) "
                    "or unavailable; live safety verdicts are withheld."
                ),
                tier="zero_cost",
                limitation_note=(
                    "Cannot verify real-time exposure risk until "
                    "fresh pollutant readings are returned."
                ),
                estimated_dei_reduction_pct=0.0,
            )
        ]

    # 2. Dominant pollutant and severe lockdown rule.
    if safety_mode == "SEVERE_LOCKDOWN":
        recs.append(
            RecommendationItem(
                action_code="SEVERE_INDOOR_SEAL",
                time_of_day="All Day",
                title="Activate Severe Lockdown: Stay Indoors & Seal Gaps",
                rationale=(
                    "AQI is in Severe range (or PM2.5 > 250 ug/m3); "
                    "outdoor exercise and walking/cycling commutes are blocked."
                ),
                tier="zero_cost",
                limitation_note=(
                    "Closing windows reduces particle entry but does not "
                    "remove indoor cooking or incense smoke."
                ),
                estimated_dei_reduction_pct=25.0,
            )
        )

    elif dominant == "PM10":
        recs.append(
            RecommendationItem(
                action_code="WET_MOP_DUST_CONTROL",
                time_of_day="Morning",
                title="Use Wet Mopping & Damp Cloths Instead of Dry Sweeping",
                rationale=(
                    "PM10 (coarse dust) is dominant; damp cleaning traps "
                    "dust rather than resuspending it into breathing air."
                ),
                tier="zero_cost",
                limitation_note=(
                    "Coarse dust control lowers PM10 resuspension but "
                    "does not filter fine gases or sub-micron fumes."
                ),
                estimated_dei_reduction_pct=8.0,
            )
        )

    elif dominant in ("O3", "OZONE"):
        recs.append(
            RecommendationItem(
                action_code="SHIFT_EXERCISE_BEFORE_10AM",
                time_of_day="Morning",
                title="Schedule Outdoor Exertion Before 10 AM or After Sunset",
                rationale=(
                    "Ground-level ozone (O3) peaks under stronger afternoon sunlight."
                ),
                tier="zero_cost",
                limitation_note=(
                    "Standard N95 particulate respirators do not filter ozone gas."
                ),
                estimated_dei_reduction_pct=14.0,
            )
        )

    elif dominant in ("NO2", "CO"):
        recs.append(
            RecommendationItem(
                action_code="TRAFFIC_RECIRCULATE_EXHAUST",
                time_of_day="Evening",
                title="Avoid Arterial Traffic & Switch Vehicle AC to Recirculate",
                rationale=(
                    "NO2 and CO concentrate near heavy traffic corridors; "
                    "recirculation limits cabin intake."
                ),
                tier="zero_cost",
                limitation_note=(
                    "Suspected indoor CO accumulation requires immediate "
                    "outdoor air and safety inspection."
                ),
                estimated_dei_reduction_pct=15.0,
            )
        )

    else:
        recs.append(
            RecommendationItem(
                action_code="SHIFT_WORKOUT_INDOORS",
                time_of_day="Evening",
                title="Move Vigorous Outdoor Exercise Indoors",
                rationale=(
                    "High inhalation rates during outdoor runs multiply "
                    "fine PM2.5 intake."
                ),
                tier="zero_cost",
                limitation_note=(
                    "Indoor air without filtration still allows partial "
                    "fine-particle infiltration."
                ),
                estimated_dei_reduction_pct=18.0,
            )
        )

    # 3. Vulnerable household rule.
    if profile.vulnerable_members:
        recs.append(
            RecommendationItem(
                action_code="PROTECT_VULNERABLE_HOUSEHOLD",
                time_of_day="All Day",
                title=(
                    f"Prioritise Clean Room for "
                    f"{', '.join(profile.vulnerable_members)}"
                ),
                rationale=(
                    "Elderly adults, children, and people with asthma "
                    "face elevated risk at lower exposure levels."
                ),
                tier=(
                    "device_enabled"
                    if profile.has_hepa_purifier
                    else "low_cost"
                ),
                limitation_note=(
                    "Exposure guidance supports safer routines and is "
                    "not a medical diagnosis or treatment plan."
                ),
                estimated_dei_reduction_pct=12.0,
            )
        )

    # 4. Budget-tier tailored action.
    if profile.budget_tier == "zero_cost":
        recs.append(
            RecommendationItem(
                action_code="KITCHEN_EXHAUST_ZERO_COST",
                time_of_day="Evening",
                title="Run Kitchen Exhaust & Skip Incense/Agarbatti Indoors",
                rationale=(
                    "Zero-cost indoor source control prevents sharp "
                    "PM2.5 and combustion spikes at home."
                ),
                tier="zero_cost",
                limitation_note=(
                    "Zero-cost habits reduce indoor peaks but cannot "
                    "lower high ambient outdoor pollution."
                ),
                estimated_dei_reduction_pct=10.0,
            )
        )

    elif profile.budget_tier == "low_cost":
        recs.append(
            RecommendationItem(
                action_code="FITTED_N95_COMMUTE",
                time_of_day="Morning",
                title="Wear a Properly Fitted N95/N99 Mask on High-Exposure Trips",
                rationale=(
                    "A tight facial seal reduces fine particle penetration "
                    "during unavoidable outdoor or two-wheeler exposure."
                ),
                tier="low_cost",
                limitation_note=(
                    "Cloth or surgical masks lack seal/filtration for PM2.5; "
                    "N95 does not block CO or ozone."
                ),
                estimated_dei_reduction_pct=20.0,
            )
        )

    else:
        recs.append(
            RecommendationItem(
                action_code="HEPA_BEDROOM_NIGHT",
                time_of_day="Evening",
                title="Run CADR-Matched HEPA Purifier in Sleeping Room",
                rationale=(
                    "Continuous HEPA filtration during sleep lowers "
                    "multi-hour baseline exposure."
                ),
                tier="device_enabled",
                limitation_note=(
                    "HEPA captures particulates effectively but does not "
                    "absorb gases like NO2, CO, or O3."
                ),
                estimated_dei_reduction_pct=22.0,
            )
        )

    return recs
