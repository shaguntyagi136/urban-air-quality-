from fastapi import APIRouter, HTTPException
from app.models.simulation import SimulationRequest, SimulationResponse
from app.services.aq_provider import get_air_quality
from app.services.simulator import run_simulation
from app.services.store import store

router = APIRouter()


@router.post("/simulate", response_model=SimulationResponse)
async def simulate_routine(req: SimulationRequest) -> SimulationResponse:
    profile = store.get_profile(req.user_id)
    if not profile:
        raise HTTPException(status_code=404, detail="User profile not found")

    target_city = req.city_override or profile.city
    aq = await get_air_quality(city=target_city, mode=req.mode)
    return run_simulation(profile, aq, req)