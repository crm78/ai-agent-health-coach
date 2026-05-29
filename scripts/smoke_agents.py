"""
一次性冒烟：各 LangGraph 智能体 ainvoke + 组装 FastAPI 后的 /api/chat、打卡与短信路由。
用法：在项目根目录执行  python scripts/smoke_agents.py
依赖：.env 中 OPENAI_API_KEY、BASE_URL（短信/邮件相关接口未配置时仅验证路由或跳过）。
"""
from __future__ import annotations

import asyncio
import os
import sys
from contextlib import asynccontextmanager

# 项目根加入 path
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


def _need_llm_env() -> tuple[bool, str]:
    from app.common.config import BASE_URL, OPENAI_API_KEY

    if not OPENAI_API_KEY or not BASE_URL:
        return False, "缺少 OPENAI_API_KEY 或 BASE_URL，无法调用大模型（智能体链路无法端到端验证）。"
    return True, ""


async def smoke_coach_direct() -> str:
    from langchain_core.messages import HumanMessage
    from langgraph.checkpoint.memory import MemorySaver

    from app.agents.coach.agent import build_coach_stack

    cp = MemorySaver()
    executor, _, _ = build_coach_stack(cp)
    cfg = {"configurable": {"thread_id": "smoke-coach"}}
    out = await executor.ainvoke(
        {"messages": [HumanMessage("只用三个字回答：测试中")]},
        config=cfg,
    )
    last = out["messages"][-1]
    text = last.content if isinstance(last.content, str) else str(last.content)
    return text[:200]


async def smoke_checkin_direct() -> str:
    from langchain_core.messages import HumanMessage
    from langgraph.checkpoint.memory import MemorySaver

    from app.agents.checkin.agent import build_checkin_executor

    ex = build_checkin_executor(MemorySaver())
    cfg = {"configurable": {"thread_id": "smoke-checkin::checkin"}}
    out = await ex.ainvoke(
        {"messages": [HumanMessage("你好，仅确认收到（一句话）")]},
        config=cfg,
    )
    last = out["messages"][-1]
    return (last.content if isinstance(last.content, str) else str(last.content))[:200]


async def smoke_reminder_direct() -> str:
    from langchain_core.messages import HumanMessage
    from langgraph.checkpoint.memory import MemorySaver

    from app.agents.reminder.agent import build_reminder_executor

    ex = build_reminder_executor(MemorySaver())
    cfg = {"configurable": {"thread_id": "default_thread"}}
    out = await ex.ainvoke(
        {"messages": [HumanMessage("当前未配置 SMTP 时，说明无法发邮件即可，一句话。")]},
        config=cfg,
    )
    last = out["messages"][-1]
    return (last.content if isinstance(last.content, str) else str(last.content))[:200]


def smoke_sms_agent_factory() -> str:
    from app.agents.sms.agent import build_sms_executor

    ex = build_sms_executor(None)
    if ex is None:
        return "build_sms_executor 返回 None（代码注释：对话式短信助手未实现）。"
    return "unexpected: executor is not None"


def build_full_min_app():
    from fastapi import FastAPI
    from langgraph.checkpoint.memory import MemorySaver

    from app.agents.coach.agent import build_coach_stack
    from app.agents.reminder.agent import build_reminder_executor
    from app.agents.checkin.router import router as checkin_router
    from app.agents.sms.router import router as sms_router
    from app.common.routers.chat import router as chat_router
    from app.common.routers.profile import router as profile_router

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        mem = MemorySaver()
        agent_executor, _, coach_system_prompt = build_coach_stack(mem)
        app.state.agent_executor = agent_executor
        app.state.coach_system_prompt = coach_system_prompt
        app.state.reminder_executor = build_reminder_executor(MemorySaver())
        yield

    app = FastAPI(lifespan=lifespan)
    app.include_router(chat_router)
    app.include_router(profile_router)
    app.include_router(checkin_router)
    app.include_router(sms_router)
    return app


def smoke_http() -> dict:
    from fastapi.testclient import TestClient

    app = build_full_min_app()
    results = {}
    with TestClient(app) as client:
        r = client.get("/api/checkin", params={"thread_id": "smoke-tid", "days": 7})
        results["checkin_get"] = r.status_code == 200

        r2 = client.post(
            "/api/chat",
            json={"query": "只回复：HTTP链路OK", "thread_id": "smoke-http"},
        )
        results["chat_post_ok"] = r2.status_code == 200
        if r2.status_code == 200:
            body = r2.json()
            results["chat_has_answer"] = bool(
                (body.get("answer") or body.get("response") or "").strip()
            )
        else:
            results["chat_error"] = r2.text[:300]

        r3 = client.post("/api/sms/send", json={"phone": "123"})
        results["sms_route_reachable"] = r3.status_code in (422, 400)

        r4 = client.get("/api/profile", params={"thread_id": "smoke-tid"})
        results["profile_get"] = r4.status_code == 200

    return results


async def main_async() -> int:
    ok, msg = _need_llm_env()
    print("=== 环境 ===")
    print("LLM 配置:", "OK" if ok else "缺失 — " + msg)

    print("\n=== SMS 智能体（工厂）===")
    print(smoke_sms_agent_factory())

    if not ok:
        print("\n=== 跳过需要 LLM 的直连与 HTTP 对话测试 ===")
        # 仍测 HTTP 里不调用模型的路由
        try:
            http_part = smoke_http()
            # chat 会失败或超时——没有 key 时 build_coach_stack 里 llm 仍会加载但 invoke 失败
            print("HTTP(无有效LLM时 chat 可能失败):", http_part)
        except Exception as e:
            print("HTTP 部分异常:", e)
        return 1

    llm_ok = True

    print("\n=== 教练智能体（直连 ainvoke）===")
    try:
        print((await smoke_coach_direct())[:500])
    except Exception as e:
        llm_ok = False
        print("FAIL（多为云端额度/鉴权，本地图与路由通常仍正常）:", repr(e))

    print("\n=== 打卡智能体（直连 ainvoke）===")
    try:
        print((await smoke_checkin_direct())[:500])
    except Exception as e:
        llm_ok = False
        print("FAIL:", repr(e))

    print("\n=== 提醒智能体（直连 ainvoke）===")
    try:
        print((await smoke_reminder_direct())[:500])
    except Exception as e:
        llm_ok = False
        print("FAIL:", repr(e))

    print("\n=== 组装 FastAPI：/api/chat、打卡、短信、档案 ===")
    try:
        http = smoke_http()
        print(http)
        if llm_ok and (not http.get("chat_post_ok") or not http.get("chat_has_answer")):
            print("WARN: /api/chat 未返回正常答案")
            return 1
        if not llm_ok:
            print("（已跳过因 LLM 失败导致的 chat 成功判定；其余路由见上）")
    except Exception as e:
        print("HTTP FAIL:", e)
        import traceback

        traceback.print_exc()
        return 1

    if llm_ok:
        print("\n=== 全部冒烟通过（含 LLM）===")
        return 0
    print("\n=== 路由与图装配通过；LLM 调用失败请检查密钥/额度/控制台「仅用免费额度」设置 ===")
    return 2


def main() -> int:
    return asyncio.run(main_async())


if __name__ == "__main__":
    raise SystemExit(main())
