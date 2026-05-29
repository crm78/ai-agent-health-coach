"""Spug 模板短信 HTTP 调用（与 `测试发送验证码.py` 中 payload 一致）。"""
import json
from typing import Tuple

import httpx

from app.common.config import (
    SPUG_API_TOKEN,
    SPUG_SMS_APP_NAME,
    SPUG_TEMPLATE_URL,
    spug_configured,
)


async def send_sms_via_spug(phone: str, code: str) -> Tuple[bool, str]:
    """
    调用 Spug push 地址发送验证码。
    官方常用 JSON：targets=手机号, code=验证码, name=应用名；响应 JSON 里 code==0 表示成功。
    """
    if not spug_configured():
        return False, "未配置 SPUG_TEMPLATE_URL"

    headers = {"Content-Type": "application/json"}
    if SPUG_API_TOKEN:
        headers["Authorization"] = f"Bearer {SPUG_API_TOKEN}"

    payload = {
        "targets": phone,
        "code": code,
        "name": SPUG_SMS_APP_NAME,
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(SPUG_TEMPLATE_URL, json=payload, headers=headers)
    except Exception as e:
        return False, f"短信网关请求异常：{e}"

    if resp.status_code >= 400:
        try:
            detail = resp.text[:500]
        except Exception:
            detail = str(resp.status_code)
        return False, f"短信网关返回错误 HTTP {resp.status_code}: {detail}"

    try:
        data = resp.json()
    except json.JSONDecodeError:
        return False, f"短信网关返回非 JSON：{resp.text[:300]}"

    if not isinstance(data, dict):
        return False, "短信网关响应格式异常"

    # 兼容不同网关返回：有的用 code=0 成功，有的用 code=200 成功
    code_val = data.get("code")
    if code_val in (0, 200, "0", "200"):
        return True, ""

    if data.get("success") is True:
        return True, ""

    if data.get("success") is False:
        return False, str(data.get("message") or data.get("msg") or "发送失败")

    err = str(data.get("msg") or data.get("message") or "发送失败")
    c = code_val
    if c is not None:
        return False, f"{err} (code={c})"
    return False, err
