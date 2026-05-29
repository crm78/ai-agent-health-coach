import hashlib
import random
import re
import string
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple


def normalize_cn_mobile(phone: str) -> str:
    """只保留数字，返回 11 位国内手机号或空字符串。"""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 11 and digits.startswith("1"):
        return digits
    return ""


def is_valid_cn_mobile(phone: str) -> bool:
    return bool(normalize_cn_mobile(phone))


def generate_numeric_code(length: int = 6) -> str:
    return "".join(random.choices(string.digits, k=length))


def hash_sms_code(phone: str, code: str, pepper: str) -> str:
    raw = f"{phone}|{code}|{pepper}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_iso_utc(s: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def minutes_ago_iso(minutes: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
