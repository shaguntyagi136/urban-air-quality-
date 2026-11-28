
import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from app.services.normalizer import (
    compute_age_minutes,
    evaluate_data_status,
    normalize_fixture_payload,
    normalize_google_aq_payload,
    normalize_openaq_payload,
)
from app.services.aq_provider import (
    _CACHE,
    get_air_quality,
    resolve_fixture_for_city,
)

def test_timestamp_age():
    old_time = (
        datetime.now(timezone.utc) - timedelta(hours=4)
    ).isoformat()

    age = compute_age_minutes(old_time)

    assert age >= 239
    assert compute_age_minutes(None) == 0

    print("PASS: Timestamp age calculation")

def test_data_status():
    assert evaluate_data_status("LIVE_GOOGLE", 10, True) == "FRESH"
    assert evaluate_data_status("SIMULATED", 10, True) == "SIMULATED"
    assert evaluate_data_status("LIVE_OPENAQ", 181, True) == "STALE"
    assert evaluate_data_status("LIVE_GOOGLE", 10, False) == "UNAVAILABLE"

    print("PASS: Data freshness and availability")

def test_fixture_normalization():
    for city in ["Delhi", "Noida", "Bengaluru"]:
        result = resolve_fixture_for_city(city)

        assert result.location.city == city
        assert result.pollutants.pm25 is not None
        assert result.pollutants.pm25.value is not None
        assert result.aqi.category is not None

        print(
            f"PASS: {city} fixture | "
            f"PM2.5: {result.pollutants.pm25.value} | "
            f"Category: {result.aqi.category}"
        )

def test_google_normalization():
    timestamp = datetime.now(timezone.utc).isoformat()

    raw = {
        "dateTime": timestamp,
        "indexes": [
            {
                "code": "ind_cpcb",
                "aqi": 180,
                "dominantPollutant": "pm25",
            },
            {
                "code": "uaqi",
                "aqi": 150,
                "dominantPollutant": "pm25",
            },
        ],
        "pollutants": [
            {
                "code": "pm25",
                "concentration": {
                    "value": 75.0,
                    "units": "MICROGRAMS_PER_CUBIC_METER",
                },
            },
            {
                "code": "pm10",
                "concentration": {
                    "value": 120.0,
                    "units": "MICROGRAMS_PER_CUBIC_METER",
                },
            },
            {
                "code": "no2",
                "concentration": {
                    "value": 20.0,
                    "units": "PARTS_PER_BILLION",
                },
            },
            {
                "code": "o3",
                "concentration": {
                    "value": 30.0,
                    "units": "PARTS_PER_BILLION",
                },
            },
        ],
    }

    result = normalize_google_aq_payload(
        raw,
        city="Delhi",
        lat=28.6139,
        lon=77.2090,
    )

    assert result is not None
    assert result.source == "LIVE_GOOGLE"
    assert result.aqi.local_value == 180
    assert result.aqi.universal_value == 150
    assert result.pollutants.pm25.value == 75.0
    assert result.pollutants.pm10.value == 120.0
    assert result.pollutants.no2.value == 20.0
    assert result.pollutants.o3.value == 30.0

    print("PASS: Google AQ normalization")

def test_openaq_normalization():
    timestamp = datetime.now(timezone.utc).isoformat()

    measurements = [
        {
            "parameter": {"name": "pm25"},
            "value": 65.0,
            "period": {
                "datetimeTo": {"utc": timestamp}
            },
        },
        {
            "parameter": {"name": "pm10"},
            "value": 110.0,
            "period": {
                "datetimeTo": {"utc": timestamp}
            },
        },
    ]

    result = normalize_openaq_payload(
        measurements,
        city="Noida",
        lat=28.5355,
        lon=77.3910,
    )

    assert result is not None
    assert result.source == "LIVE_OPENAQ"
    assert result.pollutants.pm25.value == 65.0
    assert result.pollutants.pm10.value == 110.0
    assert result.aqi.local_value is None

    print("PASS: OpenAQ normalization")

def test_missing_pm25():
    google_result = normalize_google_aq_payload(
        {"indexes": [], "pollutants": []},
        city="Delhi",
        lat=28.6139,
        lon=77.2090,
    )

    openaq_result = normalize_openaq_payload(
        [],
        city="Delhi",
        lat=28.6139,
        lon=77.2090,
    )

    assert google_result is None
    assert openaq_result is None

    print("PASS: Missing PM2.5 handling")

async def test_provider_simulated_mode():
    _CACHE.clear()

    for city in ["Delhi", "Noida", "Bengaluru"]:
        result = await get_air_quality(
            city=city,
            mode="simulated",
        )

        assert result.location.city == city
        assert result.pollutants.pm25 is not None
        assert result.source == "SIMULATED"

        print(
            f"PASS: Simulated provider | "
            f"{city} | PM2.5: {result.pollutants.pm25.value}"
        )

async def test_provider_waterfall():
    _CACHE.clear()

    # First, verify that Google is preferred.
    google_result = resolve_fixture_for_city("Delhi")

    with patch(
        "app.services.aq_provider._fetch_google_aq",
        new_callable=AsyncMock,
        return_value=google_result,
    ) as google_mock:

        with patch(
            "app.services.aq_provider._fetch_openaq",
            new_callable=AsyncMock,
        ) as openaq_mock:

            result = await get_air_quality(
                city="Delhi",
                mode="auto",
            )

            assert result is google_result
            google_mock.assert_awaited_once()
            openaq_mock.assert_not_awaited()

    print("PASS: Google provider has first priority")

    # Next, verify OpenAQ fallback when Google fails.
    _CACHE.clear()

    openaq_result = resolve_fixture_for_city("Noida")

    with patch(
        "app.services.aq_provider._fetch_google_aq",
        new_callable=AsyncMock,
        return_value=None,
    ):

        with patch(
            "app.services.aq_provider._fetch_openaq",
            new_callable=AsyncMock,
            return_value=openaq_result,
        ) as openaq_mock:

            result = await get_air_quality(
                city="Delhi",
                mode="auto",
            )

            assert result is openaq_result
            openaq_mock.assert_awaited_once()

    print("PASS: OpenAQ fallback works")

def main():
    print("\nSTARTING SUB-PHASE 2.1 TESTS\n")

    test_timestamp_age()
    test_data_status()
    test_fixture_normalization()
    test_google_normalization()
    test_openaq_normalization()
    test_missing_pm25()

    asyncio.run(test_provider_simulated_mode())
    asyncio.run(test_provider_waterfall())

    print("\n" + "=" * 45)
    print("ALL SUB-PHASE 2.1 TESTS PASSED!")
    print("=" * 45)

if __name__ == "__main__":
    main()