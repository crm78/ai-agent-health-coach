from fastapi import APIRouter, HTTPException

from app.common.models import ProfileResponse, ProfileUpsertBody
from app.common.user_db import load_document, merge_profile

router = APIRouter(tags=["profile"])


@router.get("/api/profile", response_model=ProfileResponse)
async def get_profile(thread_id: str):
    tid = (thread_id or "").strip()
    if not tid:
        raise HTTPException(status_code=422, detail="缺少 thread_id")
    doc = await load_document(tid)
    return ProfileResponse(profile=doc.get("profile") or {})


@router.post("/api/profile", response_model=ProfileResponse)
async def upsert_profile(body: ProfileUpsertBody):
    payload = body.model_dump(exclude={"thread_id"}, exclude_none=True)
    try:
        prof = await merge_profile(body.thread_id.strip(), payload)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return ProfileResponse(profile=prof)


@router.get("/api/profile/stats")
async def profile_stats(thread_id: str):
    tid = (thread_id or "").strip()
    if not tid:
        raise HTTPException(status_code=422, detail="缺少 thread_id")
    doc = await load_document(tid)
    check_ins = doc.get("check_ins") or []
    meals = doc.get("meals") or []
    day_set = {c.get("date") for c in check_ins if isinstance(c.get("date"), str)}
    total_days = len(day_set)
    total_kcal = 0.0
    for m in meals:
        try:
            total_kcal += float(m.get("calories_kcal") or 0)
        except Exception:
            continue
    return {"total_days": total_days, "total_kcal": round(total_kcal, 1)}
