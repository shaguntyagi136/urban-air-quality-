from fastapi import APIRouter
from app.api.v1 import air_quality, plan, profiles, simulate

api_router = APIRouter()
api_router.include_router(air_quality.router, tags=["Air Quality"])
api_router.include_router(profiles.router, tags=["Profiles & Personas"])
api_router.include_router(plan.router, tags=["Daily Plan & DEI"])
api_router.include_router(simulate.router, tags=["What-If Simulator"])