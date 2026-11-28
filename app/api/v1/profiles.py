from fastapi import APIRouter, HTTPException
from app.models.profile import ProfileQuickCreate, UserProfile
from app.services.store import store

router = APIRouter()


@router.get("/personas", response_model=list[UserProfile])
def list_personas() -> list[UserProfile]:
    return store.list_personas()


@router.get("/profiles/{user_id}", response_model=UserProfile)
def get_profile(user_id: str) -> UserProfile:
    prof = store.get_profile(user_id)
    if not prof:
        raise HTTPException(status_code=404, detail="Profile not found")
    return prof


@router.post("/profiles", response_model=UserProfile)
def create_or_update_profile(payload: ProfileQuickCreate) -> UserProfile:
    return store.create_quick_profile(payload)