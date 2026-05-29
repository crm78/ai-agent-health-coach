# 把每个用户的档案、吃饭记录、打卡记录存进本机 SQLite，要用的时候再读出来，让助手和动态上下文能认人、不瞎编
import json
import os
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import Any, AsyncIterator, Dict, List, Optional

import aiosqlite

DB_PATH = "./user_data.db"
_SQLITE_BUSY_MS = int(os.getenv("SQLITE_BUSY_TIMEOUT_MS", "8000"))


@asynccontextmanager
async def user_db_connection() -> AsyncIterator[aiosqlite.Connection]:
    """统一连接参数：写冲突时等待而非立刻 SQLITE_BUSY。"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"PRAGMA busy_timeout={_SQLITE_BUSY_MS}")
        yield db


def _loads(raw: Optional[str], default: Any) -> Any:
    return default if not raw else json.loads(raw)


def _dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


async def init_db():
    """创建 user_profile、sms_codes 与 phone_to_thread 表（若不存在）。"""
    async with user_db_connection() as db:
        # 持久化到磁盘文件后，多连接并发读更友好（对对话+定时任务同库场景尤甚）
        await db.execute("PRAGMA journal_mode=WAL;")
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS user_profile (
                thread_id TEXT PRIMARY KEY,
                profile TEXT,
                meals TEXT,
                check_ins TEXT
            )
            """
        )
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS sms_codes (
                phone TEXT PRIMARY KEY,
                code_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                last_send_at TEXT,
                sends_day TEXT,
                sends_count INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        # 手机号 -> thread_id 映射表（一个手机号只能对应一个账号）
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS phone_to_thread (
                phone TEXT PRIMARY KEY,
                thread_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        await db.commit()


async def load_document(thread_id: str) -> Dict[str, Any]:
    """按 thread_id 读一行；无记录则返回空 profile/meals/check_ins。"""
    async with user_db_connection() as db:
        cur = await db.execute(
            "SELECT profile, meals, check_ins FROM user_profile WHERE thread_id = ?",
            (thread_id,),
        )
        row = await cur.fetchone()
        if not row:
            return {"profile": {}, "meals": [], "check_ins": []}
        return {
            "profile": _loads(row[0], {}),
            "meals": _loads(row[1], []),
            "check_ins": _loads(row[2], []),
        }


async def list_thread_ids() -> List[str]:
    """所有已落库的用户会话 ID（用于定时发日报/周报）。"""
    async with user_db_connection() as db:
        cur = await db.execute("SELECT thread_id FROM user_profile")
        rows = await cur.fetchall()
        return [r[0] for r in rows]


async def touch_last_active(thread_id: str, doc: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """记录用户在应用内最近一次活动时间（UTC ISO），用于「今日是否登录」判断。
    若传入已加载的 doc，可避免重复读库（与对话链路合并查询时复用）。"""
    if doc is None:
        doc = await load_document(thread_id)
    prof = doc.setdefault("profile", {})
    prof["last_active_at"] = datetime.now(timezone.utc).isoformat()
    doc["profile"] = prof
    await save_document(thread_id, doc)
    return doc


async def save_document(thread_id: str, doc: Dict[str, Any]):
    """整行覆盖写入（INSERT OR REPLACE）该 thread_id 的三块 JSON。"""
    async with user_db_connection() as db:
        await db.execute(
            """
            INSERT OR REPLACE INTO user_profile (thread_id, profile, meals, check_ins)
            VALUES (?, ?, ?, ?)
            """,
            (
                thread_id,
                _dumps(doc["profile"]),
                _dumps(doc["meals"]),
                _dumps(doc["check_ins"]),
            ),
        )
        await db.commit()


def _safe_float(v: Any) -> Optional[float]:
    try:
        if v is None:
            return None
        x = float(v)
        if x != x:
            return None
        return x
    except (TypeError, ValueError):
        return None


def _safe_int(v: Any) -> Optional[int]:
    try:
        if v is None:
            return None
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _normalize_gender(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in ("m", "male", "男", "1"):
        return "male"
    if s in ("f", "female", "女", "2"):
        return "female"
    if s in ("male", "female"):
        return s
    return None


def _normalize_activity(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in ("sedentary", "light", "moderate", "active", "extra"):
        return s
    full = str(v)
    if "久坐" in full or "基本不运动" in full:
        return "sedentary"
    if "轻度" in full:
        return "light"
    if "中度" in full:
        return "moderate"
    if "高度" in full or "很高" in full:
        return "active"
    return None


async def merge_profile(thread_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
    """
    合并写入 profile 字段（与 Agent user_profile 工具同一套键），不改动 meals/check_ins。
    """
    tid = (thread_id or "").strip()
    if not tid:
        raise ValueError("thread_id 不能为空")

    doc = await load_document(tid)
    prof = doc.setdefault("profile", {})

    if "nickname" in updates and updates["nickname"] is not None:
        prof["nickname"] = str(updates["nickname"]).strip()[:64]

    if "height_cm" in updates and updates["height_cm"] is not None:
        v = _safe_float(updates["height_cm"])
        if v is not None and 50 <= v <= 250:
            prof["height_cm"] = v

    if "weight_kg" in updates and updates["weight_kg"] is not None:
        v = _safe_float(updates["weight_kg"])
        if v is not None and 20 <= v <= 300:
            prof["weight_kg"] = v

    if "age" in updates and updates["age"] is not None:
        a = _safe_int(updates["age"])
        if a is not None and 5 <= a <= 120:
            prof["age"] = a

    if "gender" in updates and updates["gender"] is not None:
        g = _normalize_gender(updates["gender"])
        if g:
            prof["gender"] = g

    if "activity_level" in updates and updates["activity_level"] is not None:
        al = _normalize_activity(updates["activity_level"])
        if al:
            prof["activity_level"] = al

    if "target_weight_kg" in updates and updates["target_weight_kg"] is not None:
        v = _safe_float(updates["target_weight_kg"])
        if v is not None and 20 <= v <= 300:
            prof["target_weight_kg"] = v

    if "target_date" in updates and updates["target_date"] is not None:
        s = str(updates["target_date"]).strip()[:32]
        if s:
            prof["target_date"] = s

    if "contact_email" in updates:
        raw = updates["contact_email"]
        if raw is None:
            pass
        else:
            s = str(raw).strip()[:128]
            if s == "":
                prof["contact_email"] = ""
            elif "@" in s:
                prof["contact_email"] = s

    if "reminder_email_enabled" in updates and updates["reminder_email_enabled"] is not None:
        prof["reminder_email_enabled"] = bool(updates["reminder_email_enabled"])

    if "daily_digest_enabled" in updates and updates["daily_digest_enabled"] is not None:
        prof["daily_digest_enabled"] = bool(updates["daily_digest_enabled"])

    if "weekly_digest_enabled" in updates and updates["weekly_digest_enabled"] is not None:
        prof["weekly_digest_enabled"] = bool(updates["weekly_digest_enabled"])

    doc["profile"] = prof
    await save_document(tid, doc)
    return prof


def today_str() -> str:
    """今日日期 YYYY-MM-DD，与 meals/check_ins 的 date 字段一致。"""
    return date.today().isoformat()


async def get_thread_id_by_phone(phone: str) -> Optional[str]:
    """根据手机号获取对应的 thread_id，如果不存在返回 None"""
    async with user_db_connection() as db:
        cur = await db.execute(
            "SELECT thread_id FROM phone_to_thread WHERE phone = ?",
            (phone,),
        )
        row = await cur.fetchone()
        return row[0] if row else None


async def bind_phone_to_thread(phone: str, thread_id: str) -> None:
    """绑定手机号到 thread_id（一个手机号只能绑定一个账号）"""
    async with user_db_connection() as db:
        created_at = datetime.now(timezone.utc).isoformat()
        await db.execute(
            """
            INSERT OR IGNORE INTO phone_to_thread (phone, thread_id, created_at)
            VALUES (?, ?, ?)
            """,
            (phone, thread_id, created_at),
        )
        await db.commit()
