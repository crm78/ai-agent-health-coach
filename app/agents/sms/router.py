from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.common import utils
from app.common.models import SmsSendBody, SmsSimpleResponse, SmsVerifyBody
from app.common.sms_store import can_send, save_code_after_send, verify_code
from app.common.user_db import get_thread_id_by_phone, bind_phone_to_thread
from app.services.sms_spug import send_sms_via_spug

router = APIRouter(prefix="/api/sms", tags=["sms"])


class SmsVerifyResponse(BaseModel):
    ok: bool
    message: str
    thread_id: str = ""
    is_new_user: bool = False


@router.post("/send", response_model=SmsSimpleResponse)
async def sms_send(body: SmsSendBody) -> SmsSimpleResponse:
    p = utils.normalize_cn_mobile(body.phone)
    if not p:
        raise HTTPException(422, "手机号格式不正确")
    ok, err = await can_send(p)
    if not ok:
        return SmsSimpleResponse(ok=False, message=err)
    code = utils.generate_numeric_code(6)
    sent_ok, serr = await send_sms_via_spug(p, code)
    if not sent_ok:
        return SmsSimpleResponse(ok=False, message=serr)
    await save_code_after_send(p, code)
    return SmsSimpleResponse(ok=True, message="验证码已发送")


@router.post("/verify", response_model=SmsVerifyResponse)
async def sms_verify(body: SmsVerifyBody) -> SmsVerifyResponse:
    """验证短信验证码，并返回对应的 thread_id（手机号去重）"""
    p = utils.normalize_cn_mobile(body.phone)
    if not p:
        raise HTTPException(422, "手机号格式不正确")
    
    # 验证验证码
    ok, msg = await verify_code(p, body.code.strip())
    if not ok:
        return SmsVerifyResponse(ok=False, message=msg)
    
    # 检查手机号是否已注册
    existing_thread_id = await get_thread_id_by_phone(p)
    
    if existing_thread_id:
        # 手机号已注册，直接登录
        return SmsVerifyResponse(
            ok=True,
            message="该手机号已注册，已为您自动登录",
            thread_id=existing_thread_id,
            is_new_user=False
        )
    else:
        # 新用户，使用手机号作为 thread_id 并绑定
        await bind_phone_to_thread(p, p)
        return SmsVerifyResponse(
            ok=True,
            message="验证成功，欢迎新用户！",
            thread_id=p,
            is_new_user=True
        )
