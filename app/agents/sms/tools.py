"""LangChain 工具封装（若未来接入短信智能体）。"""
from langchain_core.tools import tool

from app.common import utils
from app.common.config import SMS_CODE_TTL_MINUTES
from app.common.sms_store import can_send, save_code_after_send, verify_code
from app.services.sms_spug import send_sms_via_spug


@tool
async def send_sms_code(phone: str) -> str:
    """向手机号发送 6 位验证码（受频率与每日上限限制）。"""
    p = utils.normalize_cn_mobile(phone)
    if not p:
        return "手机号格式不正确（需 11 位 1 开头）。"
    ok, err = await can_send(p)
    if not ok:
        return err
    code = utils.generate_numeric_code(6)
    sent_ok, serr = await send_sms_via_spug(p, code)
    if not sent_ok:
        return f"短信发送失败，未保存验证码：{serr}"
    await save_code_after_send(p, code)
    return f"验证码已发送，请查收短信（{SMS_CODE_TTL_MINUTES} 分钟内有效）。"


@tool
async def verify_sms_code(phone: str, code: str) -> str:
    """校验验证码。"""
    p = utils.normalize_cn_mobile(phone)
    if not p:
        return "手机号格式不正确。"
    _ok, msg = await verify_code(p, (code or "").strip())
    return msg


sms_tools = [send_sms_code, verify_sms_code]
