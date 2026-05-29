"""从用户文档生成日报/周报纯文本（定时任务发邮件用，不经过大模型）。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set, Tuple


def _parse_iso_date(s: Optional[str]) -> Optional[date]:
    if not s or not isinstance(s, str):
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def last_active_local_date(last_active_at: Optional[str], tz) -> Optional[date]:
    """last_active_at 为 UTC ISO 字符串，转为用户时区日期。"""
    if not last_active_at:
        return None
    try:
        raw = last_active_at.replace("Z", "+00:00")
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(tz).date()
    except (TypeError, ValueError):
        return None


def _filter_meals_by_date_range(
    meals: List[Dict[str, Any]], start: date, end: date
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for m in meals:
        d = _parse_iso_date(m.get("date"))
        if d and start <= d <= end:
            out.append(m)
    return out


def _filter_checkins_by_date_range(
    check_ins: List[Dict[str, Any]], start: date, end: date
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for c in check_ins:
        d = _parse_iso_date(c.get("date"))
        if d and start <= d <= end:
            out.append(c)
    return out


def _week_stats(check_ins: List[Dict[str, Any]], start: date, end: date) -> Tuple[int, int, int]:
    """返回 (有打卡的不同天数, 窗口天数, 从 end 往前连续有打卡的天数)。"""
    valid_days: Set[date] = set()
    for c in check_ins:
        d = _parse_iso_date(c.get("date"))
        if d and start <= d <= end:
            valid_days.add(d)
    done_days = len(valid_days)
    window = (end - start).days + 1
    streak = 0
    cursor = end
    while cursor >= start:
        if cursor in valid_days:
            streak += 1
            cursor -= timedelta(days=1)
        else:
            break
    return done_days, window, streak


def build_daily_digest_body(
    doc: Dict[str, Any],
    *,
    yesterday: date,
    today: date,
    tz,
) -> str:
    """日报：昨日小结 + 今日是否登录/是否打卡提醒。"""
    prof = doc.get("profile") or {}
    meals = doc.get("meals") or []
    check_ins = doc.get("check_ins") or []
    nick = (prof.get("nickname") or "朋友").strip() or "朋友"
    y_iso, t_iso = yesterday.isoformat(), today.isoformat()

    y_meals = [m for m in meals if m.get("date") == y_iso]
    y_checks = [c for c in check_ins if c.get("date") == y_iso]
    t_checks = [c for c in check_ins if c.get("date") == t_iso]

    lines: List[str] = [
        f"{nick} 你好～",
        "",
        f"【昨日小结】{y_iso}",
    ]
    if y_meals:
        total = sum(float(m.get("calories_kcal") or 0) for m in y_meals)
        lines.append(f"- 饮食：共 {len(y_meals)} 餐，合计约 {total:.0f} 千卡。")
        for m in y_meals[:8]:
            lines.append(
                f"  · {m.get('meal_type', '')}: {m.get('description', '')} "
                f"（{m.get('calories_kcal', 0)} kcal）"
            )
        if len(y_meals) > 8:
            lines.append(f"  · … 另有 {len(y_meals) - 8} 餐未列出")
    else:
        lines.append("- 饮食：昨日暂无记录。")

    if y_checks:
        lines.append(f"- 打卡：{len(y_checks)} 次。")
        for c in y_checks[:8]:
            lines.append(f"  · [{c.get('type', '')}] {c.get('note', '') or ''}")
        if len(y_checks) > 8:
            lines.append(f"  · … 另有 {len(y_checks) - 8} 条未列出")
    else:
        lines.append("- 打卡：昨日暂无记录。")

    lines.extend(["", "【今日提醒】"])
    la = last_active_local_date(prof.get("last_active_at"), tz)
    if la is None or la < today:
        lines.append("- 今天还没在应用里互动过，有空来和小减打个招呼吧～")
    else:
        lines.append("- 今天已在应用里互动过 👍")

    if not t_checks:
        lines.append("- 今日尚未打卡，动一动或记一笔都算进步 💪")
    else:
        lines.append(f"- 今日已打卡 {len(t_checks)} 次，继续保持～")

    lines.extend(["", "—— 小减（本邮件为系统自动发送）"])
    return "\n".join(lines)


def build_weekly_digest_body(
    doc: Dict[str, Any],
    *,
    end: date,
    days: int = 7,
) -> str:
    """周报：过去 rolling `days` 天、截止到 end（含）。"""
    prof = doc.get("profile") or {}
    meals = doc.get("meals") or []
    check_ins = doc.get("check_ins") or []
    nick = (prof.get("nickname") or "朋友").strip() or "朋友"
    start = end - timedelta(days=days - 1)

    w_meals = _filter_meals_by_date_range(meals, start, end)
    w_checks = _filter_checkins_by_date_range(check_ins, start, end)
    done_days, window, streak = _week_stats(check_ins, start, end)
    meal_days = len({str(m.get("date")) for m in w_meals if m.get("date")})

    total_cal = sum(float(m.get("calories_kcal") or 0) for m in w_meals)
    lines: List[str] = [
        f"{nick} 你好～",
        "",
        f"【本周小结】{start.isoformat()} ～ {end.isoformat()}（共 {days} 天）",
        f"- 有饮食记录的天数：{meal_days} / {window}",
        f"- 有打卡记录的天数：{done_days} / {window}",
        f"- 从 {end.isoformat()} 往前连续打卡天数（窗口内）：约 {streak} 天",
        f"- 本窗口饮食总热量（已记录部分）：约 {total_cal:.0f} 千卡",
        "",
        "【打卡摘录（最近若干条）】",
    ]
    if not w_checks:
        lines.append("- 该时段内暂无打卡记录。")
    else:
        for c in w_checks[-15:]:
            lines.append(f"- {c.get('date')} [{c.get('type', '')}] {c.get('note', '') or ''}")

    lines.extend(
        [
            "",
            "坚持记录的人更容易看到变化，下周也一起加油～",
            "",
            "—— 小减（本邮件为系统自动发送）",
        ]
    )
    return "\n".join(lines)
