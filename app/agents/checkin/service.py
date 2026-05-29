"""打卡业务逻辑：供工具与 HTTP 路由共用。"""
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.common import user_db

ALLOWED_CHECKIN_TYPES = {"exercise", "diet", "weight", "sleep", "water"}
ALLOWED_INTENSITY = {"low", "medium", "high"}


async def append_checkin(
    thread_id: str,
    entry_type: str,
    note: Optional[str] = None,
    weight_kg: Optional[float] = None,
    duration_min: Optional[int] = None,
    intensity: Optional[str] = None,
    calories_kcal: Optional[float] = None,
) -> Tuple[bool, str]:
    et = (entry_type or "").strip().lower()
    if not et or et not in ALLOWED_CHECKIN_TYPES:
        return False, f"entry_type 必须为 {ALLOWED_CHECKIN_TYPES}"
    if et in {"exercise", "diet", "sleep", "water"} and not note:
        return False, f"{et} 需要 note"
    if et == "weight" and weight_kg is None:
        return False, "weight 需要 weight_kg"
    if weight_kg is not None and weight_kg <= 0:
        return False, "weight_kg 必须为正数"
    if duration_min is not None and duration_min <= 0:
        return False, "duration_min 必须为正整数"
    if intensity is not None and intensity not in ALLOWED_INTENSITY:
        return False, "intensity 仅支持 low/medium/high"
    if calories_kcal is not None and calories_kcal < 0:
        return False, "calories_kcal 不能为负数"

    doc = await user_db.load_document(thread_id)
    doc.setdefault("check_ins", []).append(
        {
            "date": user_db.today_str(),
            "type": et,
            "note": note,
            "weight_kg": weight_kg,
            "duration_min": duration_min,
            "intensity": intensity,
            "calories_kcal": calories_kcal,
        }
    )
    await user_db.save_document(thread_id, doc)
    extra = f"，体重 {weight_kg} kg" if weight_kg is not None else ""
    return True, f"已记录打卡：{et}，{note}{extra}"


def build_done_today_text_from_doc(doc: Dict[str, Any]) -> str:
    """基于已加载文档判断今日是否已打卡（供 HTTP 路由合并读库）。"""
    today = user_db.today_str()
    check_ins = doc.get("check_ins") or []
    today_records = [c for c in check_ins if c.get("date") == today]
    if today_records:
        return f"DONE: 今天已打卡 {len(today_records)} 条。"
    return "NOT_DONE: 今天尚未打卡。"


def build_progress_text_from_doc(doc: Dict[str, Any], days: int = 7) -> str:
    """基于已加载文档生成进度摘要（供 HTTP 路由合并读库）。"""
    dmax = max(1, min(int(days), 90))
    cutoff = date.today() - timedelta(days=dmax)
    recent: List[Dict[str, Any]] = []
    for c in doc.get("check_ins") or []:
        ds = c.get("date")
        if not ds or not isinstance(ds, str):
            continue
        try:
            d = date.fromisoformat(ds)
            if d >= cutoff:
                recent.append(c)
        except ValueError:
            continue
    if not recent:
        return f"最近 {dmax} 天内暂无打卡记录。"
    done_days = sorted({c.get("date") for c in recent if isinstance(c.get("date"), str)})
    done_count = len(done_days)
    completion_rate = done_count / dmax
    day_set = set(done_days)
    streak = 0
    cursor = date.today()
    while cursor.isoformat() in day_set:
        streak += 1
        cursor -= timedelta(days=1)
    lines = [
        f"最近 {dmax} 天完成 {done_count} 天，完成率 {completion_rate:.0%}，连续打卡 {streak} 天。",
        f"最近打卡（共 {len(recent)} 条）：",
    ]
    for c in recent[-20:]:
        lines.append(f"- {c.get('date')} [{c.get('type')}] {c.get('note')}")
    return "\n".join(lines)


async def build_progress_text(thread_id: str, days: int = 7) -> str:
    doc = await user_db.load_document(thread_id)
    return build_progress_text_from_doc(doc, days)


async def build_done_today_text(thread_id: str) -> str:
    doc = await user_db.load_document(thread_id)
    return build_done_today_text_from_doc(doc)
