from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class Query(BaseModel):
    """用户提问的请求体（兼容旧版）。"""

    query: str
    thread_id: Optional[str] = None


class Answer(BaseModel):
    answer: str


class ChatMessageResponse(BaseModel):
    response: str
    answer: str


class ProfileUpsertBody(BaseModel):
    thread_id: str = Field(..., min_length=1)
    nickname: Optional[str] = None
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    age: Optional[int] = None
    gender: Optional[str] = None
    activity_level: Optional[str] = None
    target_weight_kg: Optional[float] = None
    target_date: Optional[str] = None
    contact_email: Optional[str] = None
    reminder_email_enabled: Optional[bool] = None
    daily_digest_enabled: Optional[bool] = None
    weekly_digest_enabled: Optional[bool] = None


class ProfileResponse(BaseModel):
    profile: Dict[str, Any]


class SmsSendBody(BaseModel):
    phone: str = Field(..., min_length=11, max_length=20)


class SmsVerifyBody(BaseModel):
    phone: str = Field(..., min_length=11, max_length=20)
    code: str = Field(..., min_length=4, max_length=10)


class SmsSimpleResponse(BaseModel):
    ok: bool
    message: str
    thread_id: Optional[str] = None
    is_new_user: Optional[bool] = None
