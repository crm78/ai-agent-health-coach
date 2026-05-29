from typing import Optional

from langchain_core.tools import tool
from langchain_core.runnables.config import RunnableConfig

from app.common import user_db
from app.services.weather_amap import fetch_weather_by_city


def _get_thread_id(config: RunnableConfig) -> str:
    if config and "configurable" in config:
        return config["configurable"].get("thread_id", "default_thread")
    return "default_thread"


def _bmi_category(bmi: float) -> str:
    if bmi < 18.5:
        return "偏瘦"
    if bmi < 24:
        return "正常"
    if bmi < 28:
        return "超重"
    return "肥胖"


def _profile_summary(profile: dict) -> str:
    return (
        f"【用户档案】\n"
        f"昵称: {profile.get('nickname') or '未设置'}\n"
        f"身高(cm): {profile.get('height_cm')}\n"
        f"体重(kg): {profile.get('weight_kg')}\n"
        f"年龄: {profile.get('age')}\n"
        f"性别: {profile.get('gender')}\n"
        f"活动水平: {profile.get('activity_level')}\n"
        f"目标体重(kg): {profile.get('target_weight_kg')}\n"
        f"目标日期: {profile.get('target_date')}\n"
        f"联系邮箱(打卡提醒): {profile.get('contact_email') or '未设置'}"
    )


@tool
def calculate_bmi(height: float, weight: float, config: RunnableConfig = None) -> str:
    """计算 BMI。height 单位米，weight 单位千克。"""
    print("[TOOL CALLED] calculate_bmi")
    if height <= 0 or weight <= 0:
        return "身高和体重必须为正数。"
    bmi = weight / (height ** 2)
    category = _bmi_category(bmi)
    return f"您的 BMI 是 {bmi:.1f}，属于 {category} 范围。"


@tool
def calculate_tdee(
    weight_kg: float,
    height_cm: float,
    age: int,
    gender: str,
    activity_level: str,
    config: RunnableConfig = None,
) -> str:
    """计算 BMR/TDEE 与减脂热量建议。activity_level: sedentary/light/moderate/active/extra。"""
    print("[TOOL CALLED] calculate_tdee")
    if gender == "male":
        bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age + 5
    else:
        bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age - 161
    factors = {"sedentary": 1.2, "light": 1.375, "moderate": 1.55, "active": 1.725, "extra": 1.9}
    factor = factors.get(activity_level, 1.2)
    tdee = bmr * factor
    cut = tdee - 500
    return f"BMR:{bmr:.0f} kcal, TDEE:{tdee:.0f} kcal, 减脂建议摄入{cut:.0f}~{tdee:.0f} kcal/天。"


@tool
async def user_profile(
    nickname: Optional[str] = None,
    height_cm: Optional[float] = None,
    weight_kg: Optional[float] = None,
    age: Optional[int] = None,
    gender: Optional[str] = None,
    activity_level: Optional[str] = None,
    target_weight_kg: Optional[float] = None,
    target_date: Optional[str] = None,
    contact_email: Optional[str] = None,
    config: RunnableConfig = None,
) -> str:
    """读写用户档案；传入非 None 字段则更新。"""
    print("[TOOL CALLED] user_profile")
    thread_id = _get_thread_id(config)
    doc = await user_db.load_document(thread_id)
    prof = doc.setdefault("profile", {})
    updates = {
        "nickname": nickname,
        "height_cm": height_cm,
        "weight_kg": weight_kg,
        "age": age,
        "gender": gender,
        "activity_level": activity_level,
        "target_weight_kg": target_weight_kg,
        "target_date": target_date,
        "contact_email": contact_email,
    }
    changed = [k for k, v in updates.items() if v is not None]
    if changed:
        for k in changed:
            prof[k] = updates[k]
        doc["profile"] = prof
        await user_db.save_document(thread_id, doc)
    summary = _profile_summary(prof)
    if changed:
        return f"已更新: {', '.join(changed)}。\n{summary}"
    return summary


@tool
async def record_meal(
    meal_type: str,
    description: str,
    calories_kcal: float,
    config: RunnableConfig = None,
) -> str:
    """记录一餐饮食。"""
    print("[TOOL CALLED] record_meal")
    thread_id = _get_thread_id(config)
    if not meal_type or not description or calories_kcal is None:
        return "缺少 meal_type/description/calories_kcal"
    doc = await user_db.load_document(thread_id)
    doc.setdefault("meals", []).append(
        {
            "date": user_db.today_str(),
            "meal_type": meal_type,
            "description": description,
            "calories_kcal": float(calories_kcal),
        }
    )
    await user_db.save_document(thread_id, doc)
    return f"已记录{meal_type}：{description}，约 {calories_kcal} 千卡。"


@tool
async def meal_summary_today(config: RunnableConfig = None) -> str:
    """今日已记录饮食汇总。"""
    print("[TOOL CALLED] meal_summary_today")
    thread_id = _get_thread_id(config)
    doc = await user_db.load_document(thread_id)
    today = user_db.today_str()
    todays = [m for m in doc.get("meals", []) if m.get("date") == today]
    if not todays:
        return "今日尚未记录任何饮食。"
    total = sum(float(m.get("calories_kcal") or 0) for m in todays)
    lines = [f"今日已记录 {len(todays)} 餐，合计约 {total:.0f} 千卡："]
    for m in todays:
        lines.append(f"- {m.get('meal_type')}: {m.get('description')} ({m.get('calories_kcal')} kcal)")
    return "\n".join(lines)


@tool
async def get_weather_by_city(city: str, config: RunnableConfig = None) -> str:
    """按城市查实时天气（高德）。用户没说城市时可默认「保定」。"""
    print("[TOOL CALLED] get_weather_by_city")
    return await fetch_weather_by_city(city)


coach_only_tools = [
    calculate_bmi,
    calculate_tdee,
    user_profile,
    record_meal,
    meal_summary_today,
    get_weather_by_city,
]
