from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.agents.checkin import service
from app.common.user_db import load_document, today_str

router = APIRouter(prefix="/api/checkin", tags=["checkin"])


@router.get("")
async def checkin_summary(thread_id: str, days: int = 7) -> Dict[str, Any]:
    tid = (thread_id or "").strip()
    if not tid:
        raise HTTPException(422, "缺少 thread_id")
    dmax = max(1, min(int(days), 90))
    doc = await load_document(tid)
    today_text = service.build_done_today_text_from_doc(doc)
    progress_text = service.build_progress_text_from_doc(doc, dmax)
    return {"thread_id": tid, "days": dmax, "today": today_text, "progress": progress_text}


@router.get("/dashboard")
async def checkin_dashboard(thread_id: str, target_kcal: int = 1800) -> Dict[str, Any]:
    tid = (thread_id or "").strip()
    if not tid:
        raise HTTPException(422, "缺少 thread_id")
    doc = await load_document(tid)
    today = today_str()

    meals = [m for m in doc.get("meals", []) if m.get("date") == today]
    checkins = [c for c in doc.get("check_ins", []) if c.get("date") == today]
    total_kcal = sum(float(m.get("calories_kcal") or 0) for m in meals)

    day_set = sorted({c.get("date") for c in doc.get("check_ins", []) if isinstance(c.get("date"), str)})
    streak = 0
    cursor = today
    day_lookup = set(day_set)
    # 仅按「是否每天至少一条打卡」计算连续天数
    from datetime import date, timedelta

    d = date.fromisoformat(cursor)
    while d.isoformat() in day_lookup:
        streak += 1
        d -= timedelta(days=1)

    meals_payload = [
        {
            "meal_type": str(m.get("meal_type") or "未分类"),
            "description": str(m.get("description") or ""),
            "calories_kcal": float(m.get("calories_kcal") or 0),
        }
        for m in meals
    ]
    checkins_payload = [
        {
            "type": str(c.get("type") or "checkin"),
            "note": str(c.get("note") or ""),
            "duration_min": c.get("duration_min"),
            "intensity": c.get("intensity"),
        }
        for c in checkins
    ]
    target = max(1, int(target_kcal))
    remaining = max(0.0, float(target) - total_kcal)
    return {
        "thread_id": tid,
        "date": today,
        "target_kcal": target,
        "total_kcal": round(total_kcal, 1),
        "remaining_kcal": round(remaining, 1),
        "streak_days": streak,
        "meals": meals_payload,
        "checkins": checkins_payload,
    }


class CheckinCreateBody(BaseModel):
    thread_id: str = Field(..., min_length=1)
    entry_type: str
    note: Optional[str] = None
    weight_kg: Optional[float] = None
    duration_min: Optional[int] = None
    intensity: Optional[str] = None
    calories_kcal: Optional[float] = None


@router.get("/today")
async def checkin_today(thread_id: str) -> Dict[str, Any]:
    tid = (thread_id or "").strip()
    if not tid:
        raise HTTPException(422, "缺少 thread_id")
    doc = await load_document(tid)
    text = service.build_done_today_text_from_doc(doc)
    done = text.startswith("DONE")
    return {"thread_id": tid, "summary": text, "done": done}


@router.get("/progress")
async def checkin_progress(thread_id: str, days: int = 7) -> Dict[str, Any]:
    tid = (thread_id or "").strip()
    if not tid:
        raise HTTPException(422, "缺少 thread_id")
    dmax = max(1, min(int(days), 90))
    doc = await load_document(tid)
    text = service.build_progress_text_from_doc(doc, dmax)
    return {"thread_id": tid, "days": dmax, "summary": text}


@router.post("")
async def checkin_create(body: CheckinCreateBody) -> Dict[str, Any]:
    ok, msg = await service.append_checkin(
        body.thread_id.strip(),
        body.entry_type,
        note=body.note,
        weight_kg=body.weight_kg,
        duration_min=body.duration_min,
        intensity=body.intensity,
        calories_kcal=body.calories_kcal,
    )
    if not ok:
        raise HTTPException(422, msg)
    return {"ok": True, "message": msg}
