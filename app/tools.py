# app/tools.py
from langchain_core.tools import tool
from langchain_core.runnables.config import RunnableConfig
from langchain_openai import ChatOpenAI
from app.common.config import ZHISHI_BASE_URL, OPENAI_API_KEY, AMAP_API_KEY, ZHISHI_API_KEY
import httpx
from typing import Optional
from app.common import user_db
import os
import base64
import asyncio
from pathlib import Path

# ---------- 全局共享 LLM 实例（用于图片分析 - 智谱AI）----------
_vision_llm = ChatOpenAI(
    base_url=ZHISHI_BASE_URL,                # 应为 "https://open.bigmodel.cn/api/paas/v4"
    api_key=ZHISHI_API_KEY,                  # 智谱AI的API Key
    model="glm-4v-flash",                    # 智谱AI免费视觉模型
    temperature=0,
    timeout=60,
    max_retries=2
)

def _get_thread_id(config: RunnableConfig) -> str:
    if config and "configurable" in config:
        return config["configurable"].get("thread_id", "default_thread")
    return "default_thread"

# ---------- 工具1：图片分析（支持本地文件、URL、Base64）----------
@tool
async def estimate_calories_from_image(image_data: str, config: RunnableConfig = None) -> str:
    """
    分析食物照片，识别菜品并估算卡路里。
    支持：HTTP/HTTPS URL、本地文件路径、Base64 编码的图片数据。
    """
    print("[TOOL CALLED] estimate_calories_from_image (ZhipuAI)")

    # 1. 判断输入类型并转换为 Data URL 或直接 URL
    if image_data.startswith(('http://', 'https://')):
        image_url = image_data
    else:
        path = Path(image_data)
        if path.is_file():
            try:
                def _read_file():
                    with open(path, "rb") as f:
                        return f.read()
                file_bytes = await asyncio.to_thread(_read_file)
                if len(file_bytes) > 20 * 1024 * 1024:
                    return "图片文件过大，请压缩至 20MB 以内。"
                ext = path.suffix.lower()
                mime_map = {'.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
                            '.gif': 'image/gif', '.webp': 'image/webp'}
                mime_type = mime_map.get(ext, 'image/jpeg')
                b64_str = base64.b64encode(file_bytes).decode('utf-8')
                image_url = f"data:{mime_type};base64,{b64_str}"
            except Exception as e:
                return f"读取本地图片失败：{e}"
        else:
            if image_data.startswith('data:image/'):
                image_url = image_data
            else:
                image_url = f"data:image/jpeg;base64,{image_data}"

    # 2. 强化提示词，强制要求完整 JSON 且不添加额外说明
    system_msg = {
        "role": "system",
        "content": (
            "你是一个专业的食物分析师。请严格按照下面要求的JSON格式返回结果，"
            "不要输出任何多余的解释、代码块标记（如```json）或额外文字。"
        )
    }
    user_msg = {
        "role": "user",
        "content": [
            {
                "type": "text",
                "text": (
                    "请分析图片中的食物，并返回一个完整的JSON对象，必须包含以下三个字段：\n"
                    "- food_items: 一个数组，列出识别出的食物名称（如无法识别请写[\"未知食物\"]）\n"
                    "- estimated_calories: 字符串，估算的总卡路里（单位千卡），例如 \"450 kcal\"；如果无法估算请写 \"无法估算\"\n"
                    "- analysis: 字符串，简短的分析说明或饮食建议（至少一句话，不能为空）\n\n"
                    "示例正确输出：\n"
                    "{\"food_items\": [\"泡面\", \"香肠\"], \"estimated_calories\": \"550 kcal\", \"analysis\": \"泡面热量较高，建议搭配蔬菜和蛋白质。\"}\n\n"
                    "只输出JSON，不要有其他任何内容。"
                )
            },
            {"type": "image_url", "image_url": {"url": image_url}}
        ]
    }

    messages = [system_msg, user_msg]

    try:
        response = await _vision_llm.ainvoke(messages)
        content = response.content.strip()

        # 可选：去除可能包裹的代码块标记
        if content.startswith("```json"):
            content = content[7:]
        if content.startswith("```"):
            content = content[3:]
        if content.endswith("```"):
            content = content[:-3]
        content = content.strip()

        # 尝试解析 JSON 并确保字段完整
        import json
        try:
            data = json.loads(content)
            # 补全缺失字段
            if "food_items" not in data:
                data["food_items"] = ["未知食物"]
            if "estimated_calories" not in data:
                data["estimated_calories"] = "无法估算"
            if "analysis" not in data:
                data["analysis"] = "请合理搭配饮食。"
            # 重新序列化为标准 JSON
            return json.dumps(data, ensure_ascii=False)
        except json.JSONDecodeError:
            # 如果解析失败，返回原始内容（但这种情况很少）
            return content
    except Exception as e:
        print(f"[ERROR] 智谱AI调用失败: {e}")
        return f"图片分析失败：{e}"

# ---------- 工具2：BMI ----------
@tool
def calculate_bmi(height: float, weight: float, config: RunnableConfig = None) -> str:
    """计算身体质量指数（BMI），根据身高体重返回 BMI 值和健康范围。"""
    print("[TOOL CALLED] calculate_bmi")
    if height <= 0 or weight <= 0:
        return "身高和体重必须为正数。"
    bmi = weight / (height ** 2)
    if bmi < 18.5:
        category = "偏瘦"
    elif bmi < 24:
        category = "正常"
    elif bmi < 28:
        category = "超重"
    else:
        category = "肥胖"
    return f"您的 BMI 是 {bmi:.1f}，属于 {category} 范围。"

# ---------- 工具3：TDEE ----------
@tool
def calculate_tdee(weight_kg: float, height_cm: float, age: int, gender: str, activity_level: str, config: RunnableConfig = None) -> str:
    """计算基础代谢率(BMR)和每日总能量消耗(TDEE)，并给出减脂期热量建议。"""
    print("[TOOL CALLED] calculate_tdee")
    if gender == "male":
        bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age + 5
    else:
        bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age - 161
    factors = {"sedentary":1.2, "light":1.375, "moderate":1.55, "active":1.725, "extra":1.9}
    factor = factors.get(activity_level, 1.2)
    tdee = bmr * factor
    cut = tdee - 500
    return f"BMR:{bmr:.0f} kcal, TDEE:{tdee:.0f} kcal, 减脂建议摄入{cut:.0f}~{tdee:.0f} kcal/天。"

# ---------- 工具4：用户档案 ----------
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
    config: RunnableConfig = None
) -> str:
    """读写用户档案，传入参数则更新，不传则只读。返回档案摘要。"""
    print("[TOOL CALLED] user_profile")
    thread_id = _get_thread_id(config)
    print(f"[DEBUG] user_profile thread_id = {thread_id}")
    doc = await user_db.load_document(thread_id)
    prof = doc["profile"]
    updates = {
        "nickname": nickname,
        "height_cm": height_cm,
        "weight_kg": weight_kg,
        "age": age,
        "gender": gender,
        "activity_level": activity_level,
        "target_weight_kg": target_weight_kg,
        "target_date": target_date,
    }
    changed = [k for k, v in updates.items() if v is not None]
    if changed:
        for k in changed:
            prof[k] = updates[k]
        doc["profile"] = prof
        await user_db.save_document(thread_id, doc)
        print(f"[DEBUG] user_profile saved, changed: {changed}")
    p = prof
    summary = (
        f"【用户档案】\n"
        f"昵称: {p.get('nickname') or '未设置'}\n"
        f"身高(cm): {p.get('height_cm')}\n"
        f"体重(kg): {p.get('weight_kg')}\n"
        f"年龄: {p.get('age')}\n"
        f"性别: {p.get('gender')}\n"
        f"活动水平: {p.get('activity_level')}\n"
        f"目标体重(kg): {p.get('target_weight_kg')}\n"
        f"目标日期: {p.get('target_date')}"
    )
    if changed:
        return f"已更新: {', '.join(changed)}。\n{summary}"
    return summary

# ---------- 工具5：健康日志 ----------
@tool
async def health_log(
    kind: str,
    meal_type: Optional[str] = None,
    description: Optional[str] = None,
    calories_kcal: Optional[float] = None,
    duration_min: Optional[int] = None,
    intensity: Optional[str] = None,
    entry_type: Optional[str] = None,
    note: Optional[str] = None,
    weight_kg: Optional[float] = None,
    days: int = 7,
    config: RunnableConfig = None
) -> str:
    """
    健康日志工具，支持饮食记录、打卡、汇总查询。
    kind 可选：meal, check_in, summary_today, summary_progress, is_done_today
    """
    print(f"[TOOL CALLED] health_log, kind={kind}")
    from datetime import date, datetime, timedelta

    thread_id = _get_thread_id(config)
    print(f"[DEBUG] health_log thread_id = {thread_id}")
    doc = await user_db.load_document(thread_id)
    k = kind.strip().lower()

    if k == "meal":
        if not meal_type or not description or calories_kcal is None:
            return "缺少 meal_type/description/calories_kcal"
        doc["meals"].append({
            "date": user_db.today_str(),
            "meal_type": meal_type,
            "description": description,
            "calories_kcal": float(calories_kcal),
        })
        await user_db.save_document(thread_id, doc)
        print("[DEBUG] health_log meal saved")
        return f"已记录{meal_type}：{description}，约 {calories_kcal} 千卡。"

    if k == "check_in":
        allowed_types = {"exercise", "diet", "weight", "sleep", "water"}
        if not entry_type or entry_type not in allowed_types:
            return f"entry_type 必须为 {allowed_types}"
        if entry_type in {"exercise", "diet", "sleep", "water"} and not note:
            return f"{entry_type} 需要 note"
        if entry_type == "weight" and weight_kg is None:
            return "weight 需要 weight_kg"
        if weight_kg is not None and weight_kg <= 0:
            return "weight_kg 必须为正数"
        if duration_min is not None and duration_min <= 0:
            return "duration_min 必须为正整数"
        if intensity is not None and intensity not in {"low", "medium", "high"}:
            return "intensity 仅支持 low/medium/high"
        if calories_kcal is not None and calories_kcal < 0:
            return "calories_kcal 不能为负数"
        doc["check_ins"].append({
            "date": user_db.today_str(),
            "type": entry_type,
            "note": note,
            "weight_kg": weight_kg,
            "duration_min": duration_min,
            "intensity": intensity,
            "calories_kcal": calories_kcal,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        })
        await user_db.save_document(thread_id, doc)
        print("[DEBUG] health_log check_in saved")
        extra = f"，体重 {weight_kg} kg" if weight_kg is not None else ""
        return f"已记录打卡：{entry_type}，{note}{extra}"

    if k == "summary_today":
        today = user_db.today_str()
        todays = [m for m in doc["meals"] if m.get("date") == today]
        if not todays:
            return "今日尚未记录任何饮食。"
        total = sum(float(m.get("calories_kcal") or 0) for m in todays)
        lines = [f"今日已记录 {len(todays)} 餐，合计约 {total:.0f} 千卡："]
        for m in todays:
            lines.append(f"- {m.get('meal_type')}: {m.get('description')} ({m.get('calories_kcal')} kcal)")
        return "\n".join(lines)

    if k == "summary_progress":
        dmax = max(1, min(int(days), 90))
        cutoff = date.today() - timedelta(days=dmax)
        recent = []
        for c in doc["check_ins"]:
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
        completion_rate = done_count / dmax if dmax > 0 else 0.0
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

    if k == "is_done_today":
        today = user_db.today_str()
        today_records = [c for c in doc["check_ins"] if c.get("date") == today]
        if today_records:
            return f"DONE: 今天已打卡 {len(today_records)} 条。"
        return "NOT_DONE: 今天尚未打卡。"

    return f"未知 kind：{kind}。请使用 meal / check_in / summary_today / summary_progress / is_done_today。"

# ---------- 工具6：天气查询 ----------
@tool
async def get_weather_by_city(city: str, config: RunnableConfig = None) -> str:
    """根据城市名查询实时天气，并给出简短运动建议。"""
    print("[TOOL CALLED] get_weather_by_city")
    city = city.strip()
    if not city:
        return "请提供城市名，例如：北京。"
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            geo_resp = await client.get(
                "https://restapi.amap.com/v3/geocode/geo",
                params={"key": AMAP_API_KEY, "address": city}
            )
            geo_data = geo_resp.json()
        except Exception as e:
            return f"天气查询失败（地理编码异常）：{e}"
    if str(geo_data.get("status")) != "1" or not geo_data.get("geocodes"):
        return f"未找到城市「{city}」对应的地理编码。"
    geocode = geo_data["geocodes"][0]
    adcode = geocode.get("adcode")
    city_name = geocode.get("city") or city
    if not adcode:
        return f"城市「{city}」缺少 adcode。"
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            weather_resp = await client.get(
                "https://restapi.amap.com/v3/weather/weatherInfo",
                params={"key": AMAP_API_KEY, "city": adcode, "extensions": "base"}
            )
            weather_data = weather_resp.json()
        except Exception as e:
            return f"天气查询失败（实时天气异常）：{e}"
    if str(weather_data.get("status")) != "1" or not weather_data.get("lives"):
        return f"获取「{city_name}」实时天气失败。"
    live = weather_data["lives"][0]
    weather = live.get("weather", "未知")
    temperature = live.get("temperature", "未知")
    humidity = live.get("humidity", "未知")
    winddirection = live.get("winddirection", "未知")
    windpower = live.get("windpower", "未知")
    reporttime = live.get("reporttime", "")
    suggest = "适合进行中低强度户外运动。"
    if any(k in weather for k in ["雨", "雪", "雷", "雾"]):
        suggest = "建议室内训练或携带雨具。"
    elif str(temperature).isdigit() and int(temperature) >= 33:
        suggest = "气温较高，建议避开正午，补水并降低强度。"
    elif str(temperature).isdigit() and int(temperature) <= 5:
        suggest = "气温较低，建议充分热身，优先室内运动。"
    return (
        f"城市：{city_name}\n天气：{weather}\n温度：{temperature}℃\n湿度：{humidity}%\n"
        f"风向/风力：{winddirection} / {windpower}\n发布时间：{reporttime}\n运动建议：{suggest}"
    )