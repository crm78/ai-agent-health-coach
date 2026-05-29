from typing import Optional

from langchain_core.tools import tool
from langchain_core.runnables.config import RunnableConfig

from app.agents.checkin import service


def _get_thread_id(config: RunnableConfig) -> str:
    if config and "configurable" in config:
        return config["configurable"].get("thread_id", "default_thread")
    return "default_thread"


@tool
async def record_checkin(
    entry_type: str,
    note: Optional[str] = None,
    weight_kg: Optional[float] = None,
    duration_min: Optional[int] = None,
    intensity: Optional[str] = None,
    calories_kcal: Optional[float] = None,
    config: RunnableConfig = None,
) -> str:
    """
    记录一次打卡。entry_type: exercise/diet/weight/sleep/water。
    exercise/diet/sleep/water 需要 note；weight 需要 weight_kg。
    """
    print("[TOOL CALLED] record_checkin")
    thread_id = _get_thread_id(config)
    _ok, msg = await service.append_checkin(
        thread_id,
        entry_type,
        note=note,
        weight_kg=weight_kg,
        duration_min=duration_min,
        intensity=intensity,
        calories_kcal=calories_kcal,
    )
    return msg


@tool
async def query_checkin_progress(days: int = 7, config: RunnableConfig = None) -> str:
    """近 N 天打卡统计与连续天数（days 默认 7，最大 90）。"""
    print("[TOOL CALLED] query_checkin_progress")
    thread_id = _get_thread_id(config)
    return await service.build_progress_text(thread_id, days)


@tool
async def checkin_done_today(config: RunnableConfig = None) -> str:
    """查询今天是否已打卡。"""
    print("[TOOL CALLED] checkin_done_today")
    thread_id = _get_thread_id(config)
    return await service.build_done_today_text(thread_id)


checkin_tools = [record_checkin, query_checkin_progress, checkin_done_today]
