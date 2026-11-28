
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    print("PASS: Health endpoint")


def test_personas():
    response = client.get("/api/v1/personas")

    assert response.status_code == 200
    assert isinstance(response.json(), list)
    assert len(response.json()) >= 2
    print("PASS: Personas endpoint")


def test_get_profile():
    response = client.get("/api/v1/profiles/persona_rohan")

    assert response.status_code == 200
    assert response.json()["user_id"] == "persona_rohan"
    print("PASS: Get profile endpoint")


def test_missing_profile():
    response = client.get("/api/v1/profiles/nonexistent_user")

    assert response.status_code == 404
    print("PASS: Missing profile returns 404")


def test_air_quality():
    response = client.get(
        "/api/v1/air-quality",
        params={"city": "Delhi", "mode": "simulated"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["pollutants"]["pm25"]["value"] is not None
    print("PASS: Air quality endpoint")


def test_daily_plan():
    response = client.post(
        "/api/v1/plan",
        json={
            "user_id": "persona_rohan",
            "mode": "simulated",
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert data["user_id"] == "persona_rohan"
    assert "baseline_dei" in data
    assert "optimised_dei" in data
    assert "recommendations" in data

    print("PASS: Daily plan endpoint")


def test_missing_plan_profile():
    response = client.post(
        "/api/v1/plan",
        json={"user_id": "nonexistent_user"},
    )

    assert response.status_code == 404
    print("PASS: Daily plan handles missing profile")


def main():
    tests = [
        test_health,
        test_personas,
        test_get_profile,
        test_missing_profile,
        test_air_quality,
        test_daily_plan,
        test_missing_plan_profile,
    ]

    for test in tests:
        test()

    print("\n====================================")
    print("ALL SUB-PHASE 2.2 API TESTS PASSED!")
    print("====================================")


if __name__ == "__main__":
    main()
