import asyncio
import os
import traceback
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Body, Request

from app.common.config import smtp_configured
from app.common.models import ChatMessageResponse, Query
from app.common.user_db import load_document, today_str, touch_last_active

router = APIRouter(tags=["chat"])

request_semaphore = asyncio.Semaphore(10)
AGENT_INVOKE_TIMEOUT = float(os.getenv("AGENT_INVOKE_TIMEOUT", "120"))
AGENT_REMINDER_TIMEOUT = float(os.getenv("AGENT_REMINDER_TIMEOUT", "60"))


def dynamic_context_from_doc(doc: Dict[str, Any]) -> str:
    """由已加载的用户文档生成注入模型的上下文文本（纯函数，便于与单次读库合并）。"""
    profile = doc.get("profile", {})
    meals = doc.get("meals", [])
    check_ins = doc.get("check_ins", [])
    today = today_str()
    today_meals = [m for m in meals if m.get("date") == today]
    today_check_ins = [c for c in check_ins if c.get("date") == today]

    context_parts = []
    if profile and any(profile.values()):
        profile_text = (
            f"【用户档案】昵称: {profile.get('nickname', '未设置')} | "
            f"身高: {profile.get('height_cm', '未知')}cm | "
            f"体重: {profile.get('weight_kg', '未知')}kg | "
            f"年龄: {profile.get('age', '未知')} | "
            f"性别: {profile.get('gender', '未知')} | "
            f"活动水平: {profile.get('activity_level', '未知')}"
        )
        context_parts.append(profile_text)

    if today_meals:
        total_cal = sum(m.get("calories_kcal", 0) for m in today_meals)
        context_parts.append(f"【今日已记录饮食】共 {len(today_meals)} 餐，合计 {total_cal:.0f} 千卡。")
    else:
        context_parts.append("【今日尚未记录任何饮食】")

    if today_check_ins:
        context_parts.append(f"【今日已打卡】{len(today_check_ins)} 次。")
    else:
        context_parts.append("【今日尚未打卡】")

    ce = (profile.get("contact_email") or "").strip()
    context_parts.append(f"【联系邮箱(打卡提醒)】: {'已填写' if ce else '未填写'}")

    return "\n".join(context_parts)


async def build_dynamic_context(thread_id: str) -> str:
    try:
        doc = await load_document(thread_id)
    except Exception as e:
        print(f"[WARN] 加载用户文档失败: {e}")
        return ""
    return dynamic_context_from_doc(doc)


def _reminder_checkpoint_thread_id(thread_id: str) -> str:
    return f"{thread_id}::reminder"


async def _should_run_reminder_agent(thread_id: str, doc: Optional[Dict[str, Any]] = None) -> bool:
    if not smtp_configured():
        return False
    try:
        if doc is None:
            doc = await load_document(thread_id)
    except Exception:
        return False
    today = today_str()
    if any(c.get("date") == today for c in doc.get("check_ins", [])):
        return False
    prof = doc.get("profile") or {}
    if not (prof.get("contact_email") or "").strip():
        return False
    if prof.get("last_checkin_reminder_date") == today:
        return False
    return True


def _parse_chat_payload(payload: Any) -> Tuple[str, str]:
    message = ""
    thread_id = None

    if isinstance(payload, dict) and ("message" in payload or "query" in payload):
        message = payload.get("message") or payload.get("query") or ""
        thread_id = payload.get("thread_id")
    else:
        try:
            q = Query.model_validate(payload)
            message = q.query or ""
            thread_id = q.thread_id
        except Exception:
            message = ""
            thread_id = None

    return message, (thread_id or "default_thread")


def _build_messages(system_prompt_text: str, query: str) -> List[Dict[str, Any]]:
    return [
        {"role": "system", "content": system_prompt_text},
        {"role": "user", "content": [{"type": "text", "text": query}]},
    ]


async def _invoke_agent(agent_executor, messages: List[Dict[str, Any]], config: Dict[str, Any]) -> str:
    result = await asyncio.wait_for(
        agent_executor.ainvoke({"messages": messages}, config=config),
        timeout=AGENT_INVOKE_TIMEOUT,
    )
    last_msg = result["messages"][-1]
    if hasattr(last_msg, "tool_calls") and last_msg.tool_calls:
        print(f"[DEBUG] tool_calls: {last_msg.tool_calls}")
    return last_msg.content if isinstance(last_msg.content, str) else str(last_msg.content)


@router.post("/chat", response_model=ChatMessageResponse)
@router.post("/api/chat", response_model=ChatMessageResponse)
async def chat(request: Request, payload: Any = Body(...)):
    query, thread_id = _parse_chat_payload(payload)
    print(f"[REQ] thread_id={thread_id}, query={query[:50] if query else ''}")

    if not query:
        msg = "请提供问题。"
        return ChatMessageResponse(response=msg, answer=msg)

    system_prompt = getattr(request.app.state, "coach_system_prompt", "")
    agent_executor = request.app.state.agent_executor
    reminder_executor = getattr(request.app.state, "reminder_executor", None)

    async with request_semaphore:
        try:
            doc = await load_document(thread_id)
        except Exception as e:
            print(f"[WARN] 加载用户文档失败: {e}")
            doc = {"profile": {}, "meals": [], "check_ins": []}
        doc = await touch_last_active(thread_id, doc)
        config = {"configurable": {"thread_id": thread_id}}
        dynamic_context = dynamic_context_from_doc(doc)
        enhanced_system_prompt = system_prompt + "\n\n【当前用户实时数据】\n" + dynamic_context
        messages = _build_messages(enhanced_system_prompt, query)

        try:
            if reminder_executor and await _should_run_reminder_agent(thread_id, doc):
                r_cfg = {"configurable": {"thread_id": _reminder_checkpoint_thread_id(thread_id)}}
                r_messages = _build_messages(
                    "以下为同一用户的实时数据摘要，请按你的系统指令决定是否调用发信工具。",
                    "【当前用户实时数据】\n" + dynamic_context,
                )
                print("[DEBUG] 先调用邮件提醒智能体 ...")
                try:
                    await asyncio.wait_for(
                        _invoke_agent(reminder_executor, r_messages, r_cfg),
                        timeout=AGENT_REMINDER_TIMEOUT,
                    )
                    print("[DEBUG] 邮件提醒智能体完成")
                except asyncio.TimeoutError:
                    print("[WARN] 邮件提醒智能体超时，仍继续教练对话")
                except Exception as e:
                    print(f"[WARN] 邮件提醒智能体异常（忽略并继续教练）: {e}")

            print("[DEBUG] 调用教练智能体 ainvoke ...")
            answer = await _invoke_agent(agent_executor, messages, config)
            print("[DEBUG] ainvoke 完成")
            return ChatMessageResponse(response=answer, answer=answer)
        except asyncio.TimeoutError:
            print("[ERROR] ainvoke 超时")
            msg = "请求超时，请稍后重试。"
            return ChatMessageResponse(response=msg, answer=msg)
        except Exception as e:
            print(f"[ERROR] ainvoke 异常: {e}")
            traceback.print_exc()
            msg = "服务暂时不可用，请稍后重试。"
            return ChatMessageResponse(response=msg, answer=msg)
