"""定时发送昨日日报邮件、周报邮件（APScheduler）。"""
from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.common.config import SMTP_FROM, SMTP_HOST, SMTP_PASSWORD, SMTP_PORT, SMTP_USER, smtp_configured
from app.common.user_db import list_thread_ids, load_document, save_document
from app.services.digest_report import build_daily_digest_body, build_weekly_digest_body
from app.services.email_smtp import send_plain_email


def _digest_tz() -> ZoneInfo:
    name = os.getenv("DIGEST_TZ", "Asia/Shanghai")
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo("Asia/Shanghai")


def _schedules_enabled() -> bool:
    v = (os.getenv("ENABLE_SCHEDULED_DIGESTS") or "1").strip().lower()
    return v in ("1", "true", "yes", "on")


async def _send_one(to_email: str, subject: str, body: str) -> tuple[bool, str]:
    return await asyncio.to_thread(
        send_plain_email,
        SMTP_FROM or SMTP_USER,
        SMTP_PASSWORD,
        SMTP_HOST,
        SMTP_PORT,
        to_email,
        subject,
        body,
    )


async def run_daily_digest_job() -> None:
    if not smtp_configured():
        print("[digest] 跳过日报：SMTP 未配置")
        return
    tz = _digest_tz()
    now = datetime.now(tz)
    today = now.date()
    yesterday = today - timedelta(days=1)
    y_iso = yesterday.isoformat()

    ids = await list_thread_ids()
    sent = 0
    for tid in ids:
        try:
            doc = await load_document(tid)
            prof = doc.get("profile") or {}
            email = (prof.get("contact_email") or "").strip()
            if not email:
                continue
            if prof.get("daily_digest_enabled") is False:
                continue
            if prof.get("last_daily_digest_email_for") == y_iso:
                continue

            body = build_daily_digest_body(doc, yesterday=yesterday, today=today, tz=tz)
            subject = f"【小减】昨日小结与今日提醒（{y_iso}）"
            ok, err = await _send_one(email, subject, body)
            if not ok:
                print(f"[digest] 日报发送失败 thread={tid}: {err}")
                continue
            prof["last_daily_digest_email_for"] = y_iso
            doc["profile"] = prof
            await save_document(tid, doc)
            sent += 1
        except Exception as e:
            print(f"[digest] 日报处理异常 thread={tid}: {e}")
    print(f"[digest] 日报任务完成，成功发送 {sent}/{len(ids)} 封")


async def run_weekly_digest_job() -> None:
    if not smtp_configured():
        print("[digest] 跳过周报：SMTP 未配置")
        return
    tz = _digest_tz()
    now = datetime.now(tz)
    want_wd = int(os.getenv("WEEKLY_DIGEST_WEEKDAY", "6"))
    if now.weekday() != want_wd:
        return

    iso = now.isocalendar()
    week_key = f"{iso.year}-W{iso.week:02d}"
    today = now.date()
    # 周报统计「含昨天在内的过去 7 天」，不把尚未结束的今天算进热量汇总
    end = today - timedelta(days=1)

    ids = await list_thread_ids()
    sent = 0
    for tid in ids:
        try:
            doc = await load_document(tid)
            prof = doc.get("profile") or {}
            email = (prof.get("contact_email") or "").strip()
            if not email:
                continue
            if prof.get("weekly_digest_enabled") is False:
                continue
            if prof.get("last_weekly_digest_week") == week_key:
                continue

            body = build_weekly_digest_body(doc, end=end, days=7)
            subject = f"【小减】近一周健康小结（{week_key}）"
            ok, err = await _send_one(email, subject, body)
            if not ok:
                print(f"[digest] 周报发送失败 thread={tid}: {err}")
                continue
            prof["last_weekly_digest_week"] = week_key
            doc["profile"] = prof
            await save_document(tid, doc)
            sent += 1
        except Exception as e:
            print(f"[digest] 周报处理异常 thread={tid}: {e}")
    print(f"[digest] 周报任务完成 week={week_key}，成功发送 {sent}/{len(ids)} 封")


def create_digest_scheduler() -> AsyncIOScheduler | None:
    if not _schedules_enabled():
        print("[digest] ENABLE_SCHEDULED_DIGESTS 关闭，不启动定时邮件")
        return None
    tz = _digest_tz()
    hour = int(os.getenv("DAILY_DIGEST_HOUR", "20"))
    minute = int(os.getenv("DAILY_DIGEST_MINUTE", "0"))
    wh = int(os.getenv("WEEKLY_DIGEST_HOUR", "20"))
    wm = int(os.getenv("WEEKLY_DIGEST_MINUTE", "30"))
    week_dow = int(os.getenv("WEEKLY_DIGEST_WEEKDAY", "6"))

    sched = AsyncIOScheduler(timezone=tz)
    sched.add_job(
        run_daily_digest_job,
        CronTrigger(hour=hour, minute=minute, timezone=tz),
        id="daily_digest_email",
        replace_existing=True,
    )
    sched.add_job(
        run_weekly_digest_job,
        CronTrigger(day_of_week=week_dow, hour=wh, minute=wm, timezone=tz),
        id="weekly_digest_email",
        replace_existing=True,
    )
    sched.start()
    print(
        f"[digest] 已启动定时邮件：日报 {hour:02d}:{minute:02d}，"
        f"周报 weekday={week_dow} {wh:02d}:{wm:02d}（{tz.key}）"
    )
    return sched
