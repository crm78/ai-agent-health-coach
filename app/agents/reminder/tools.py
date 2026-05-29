import asyncio

from langchain_core.tools import tool
from langchain_core.runnables.config import RunnableConfig

from app.common.config import (
    SMTP_FROM,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_USER,
    smtp_configured,
)
from app.common import user_db
from app.services.email_smtp import send_plain_email


def _get_thread_id(config: RunnableConfig) -> str:
    if config and "configurable" in config:
        return config["configurable"].get("thread_id", "default_thread")
    return "default_thread"


@tool
async def send_checkin_reminder_if_needed(config: RunnableConfig = None) -> str:
    """
    当【当前用户实时数据】显示今日尚未打卡、且用户档案里已填写 contact_email 时，由助手主动调用以发送一封打卡提醒邮件。
    """
    print("[TOOL CALLED] send_checkin_reminder_if_needed")
    if not smtp_configured():
        return (
            "服务器未配置邮件（缺少 SMTP_HOST / SMTP_USER / SMTP_PASSWORD 等环境变量），"
            "无法发送提醒；请口头提醒用户打卡或稍后再试。"
        )

    thread_id = _get_thread_id(config)
    doc = await user_db.load_document(thread_id)
    prof = doc["profile"]
    today = user_db.today_str()

    today_records = [c for c in doc["check_ins"] if c.get("date") == today]
    if today_records:
        return "今日已打卡，无需发送邮件提醒。"

    to_email = (prof.get("contact_email") or "").strip()
    if not to_email:
        return "用户未在档案中设置 contact_email，无法发邮件。请引导用户留下接收提醒的邮箱（user_profile(contact_email=...)）。"
    if prof.get("reminder_email_enabled") is False:
        return "用户已关闭打卡提醒邮件。"

    if prof.get("last_checkin_reminder_date") == today:
        return "今日已向该邮箱发送过打卡提醒，无需重复发送。"

    nickname = (prof.get("nickname") or "朋友").strip() or "朋友"
    subject = "【小减】今日还没打卡哦～"
    body = (
        f"{nickname} 你好～\n\n"
        f"今天（{today}）还没有看到你的打卡记录。\n"
        f"动一动、喝杯水或记一笔饮食都算一小步，坚持就很棒 💪\n\n"
        f"（此为系统自动提醒，若已打卡请忽略。）"
    )

    ok, err = await asyncio.to_thread(
        send_plain_email,
        SMTP_FROM or SMTP_USER,
        SMTP_PASSWORD,
        SMTP_HOST,
        SMTP_PORT,
        to_email,
        subject,
        body,
    )
    if not ok:
        return f"邮件发送失败：{err}"

    prof["last_checkin_reminder_date"] = today
    doc["profile"] = prof
    await user_db.save_document(thread_id, doc)
    return f"已向 {to_email} 发送今日打卡提醒邮件。"


reminder_tools = [send_checkin_reminder_if_needed]
