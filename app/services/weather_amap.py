"""高德：地理编码 + 实时天气。"""
import httpx

from app.common.config import AMAP_API_KEY, amap_configured


def _weather_suggestion(weather: str, temperature: str) -> str:
    suggest = "适合进行中低强度户外运动。"
    if any(k in weather for k in ["雨", "雪", "雷", "雾"]):
        return "建议室内训练或携带雨具。"
    if str(temperature).isdigit() and int(temperature) >= 33:
        return "气温较高，建议避开正午，补水并降低强度。"
    if str(temperature).isdigit() and int(temperature) <= 5:
        return "气温较低，建议充分热身，优先室内运动。"
    return suggest


async def fetch_weather_by_city(city: str) -> str:
    city = (city or "").strip()
    if not city:
        return "请提供城市名，例如：北京。"
    if not amap_configured():
        return "服务器未配置 AMAP_API_KEY，无法查询天气。"

    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            geo_resp = await client.get(
                "https://restapi.amap.com/v3/geocode/geo",
                params={"key": AMAP_API_KEY, "address": city},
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
                params={"key": AMAP_API_KEY, "city": adcode, "extensions": "base"},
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
    suggest = _weather_suggestion(weather, temperature)
    return (
        f"城市：{city_name}\n天气：{weather}\n温度：{temperature}℃\n湿度：{humidity}%\n"
        f"风向/风力：{winddirection} / {windpower}\n发布时间：{reporttime}\n运动建议：{suggest}"
    )
