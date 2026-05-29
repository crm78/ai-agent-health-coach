"""短信验证码：独立表 sms_codes，限流 + 过期。"""
from __future__ import annotations

import re
import aiosqlite
from datetime import datetime, timedelta, timezone
from typing import Tuple

from app.common.config import SMS_CODE_PEPPER, SMS_CODE_TTL_MINUTES
from app.common.user_db import user_db_connection
from app.common import utils


MIN_RESEND_SECONDS = 60
MAX_SENDS_PER_DAY = 20
EXPIRE_GRACE_SECONDS = 20


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


async def _get_row(db: aiosqlite.Connection, phone: str):
    cur = await db.execute(
        "SELECT code_hash, expires_at, created_at, last_send_at, sends_day, sends_count FROM sms_codes WHERE phone = ?",
        (phone,),
    )
    return await cur.fetchone()


async def can_send(phone: str) -> Tuple[bool, str]:
    """检查是否允许发送（60 秒内不可重发；自然日最多 MAX_SENDS_PER_DAY 次）。"""
    today = _now_utc().date().isoformat()
    async with user_db_connection() as db:
        row = await _get_row(db, phone)
        if not row:
            return True, ""
        _, _, _, last_send_at, sends_day, sends_count = row
        if last_send_at:
            try:
                last = datetime.fromisoformat(last_send_at.replace("Z", "+00:00"))
                if last.tzinfo is None:
                    last = last.replace(tzinfo=timezone.utc)
                delta = _now_utc() - last
                if delta.total_seconds() < MIN_RESEND_SECONDS:
                    return False, f"发送过于频繁，请 {MIN_RESEND_SECONDS - int(delta.total_seconds())} 秒后再试"
            except Exception:
                pass
        cnt = int(sends_count or 0)
        day = sends_day or ""
        if day == today and cnt >= MAX_SENDS_PER_DAY:
            return False, f"该号码今日发送次数已达上限（{MAX_SENDS_PER_DAY} 次）"
        return True, ""


async def save_code_after_send(phone: str, code: str) -> None:
    """短信通道确认发送成功后再写入。"""
    now = _now_utc()
    expires = (now + timedelta(minutes=SMS_CODE_TTL_MINUTES)).isoformat()
    created = now.isoformat()
    h = utils.hash_sms_code(phone, code, SMS_CODE_PEPPER)
    today = now.date().isoformat()

    async with user_db_connection() as db:
        row = await _get_row(db, phone)
        new_count = 1
        if row:
            _, _, _, _ls, sends_day, sends_count = row
            if sends_day == today:
                new_count = int(sends_count or 0) + 1
        await db.execute(
            """
            INSERT INTO sms_codes (phone, code_hash, expires_at, created_at, last_send_at, sends_day, sends_count)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(phone) DO UPDATE SET
              code_hash = excluded.code_hash,
              expires_at = excluded.expires_at,
              created_at = excluded.created_at,
              last_send_at = excluded.last_send_at,
              sends_day = excluded.sends_day,
              sends_count = excluded.sends_count
            """,
            (phone, h, expires, created, created, today, new_count),
        )
        await db.commit()


async def verify_code(phone: str, code: str) -> Tuple[bool, str]:
    code_clean = re.sub(r"\D", "", (code or "").strip())
    if len(code_clean) < 4:
        return False, "验证码格式不正确"
    async with user_db_connection() as db:
        row = await _get_row(db, phone)
        if not row:
            return False, "请先获取验证码"
        code_hash, expires_at, _, _, _, _ = row
        try:
            exp = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            # 短信网关和用户端会有少量延迟，给一个小宽限避免“刚过 1 分钟就失败”的体感问题。
            if _now_utc() > (exp + timedelta(seconds=EXPIRE_GRACE_SECONDS)):
                return False, "验证码已过期，请重新获取"
        except Exception:
            return False, "验证码数据异常"
        if utils.hash_sms_code(phone, code_clean, SMS_CODE_PEPPER) != code_hash:
            return False, "验证码不正确"
        await db.execute("DELETE FROM sms_codes WHERE phone = ?", (phone,))
        await db.commit()
        return True, "验证成功"
