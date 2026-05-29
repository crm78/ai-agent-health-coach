"""
减肥助手后端入口：LangGraph 教练 + 邮件提醒、RAG、打卡/档案/短信等 HTTP 路由。
启动：uvicorn app.main:app --host 0.0.0.0 --port 8080
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()


def _cors_allow_origins() -> list[str]:
    raw = os.getenv("FRONTEND_ORIGINS") or os.getenv(
        "FRONTEND_ORIGIN", "http://YOUR_SERVER_IP:8501"
    )
    parts = [x.strip() for x in raw.split(",") if x.strip()]
    return parts if parts else ["http://YOUR_SERVER_IP:8501"]


def _checkpoint_db_path() -> str:
    return os.getenv("LANGGRAPH_CHECKPOINT_DB", os.path.join("data", "checkpoints.sqlite"))


def _ensure_parent_dir(file_path: str) -> None:
    parent = os.path.dirname(os.path.abspath(file_path))
    if parent:
        os.makedirs(parent, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    from app.agents.coach.agent import build_coach_stack
    from app.agents.reminder.agent import build_reminder_executor
    from app.agents.sms.router import router as sms_router
    from app.common.routers.chat import router as chat_router
    from app.common.routers.profile import router as profile_router
    from app.common.user_db import init_db
    from app.scheduled_digests import create_digest_scheduler

    # 初始化数据库表
    print("[STARTUP] 初始化数据库...")
    await init_db()
    print("[STARTUP] 数据库初始化完成")

    digest_sched = create_digest_scheduler()
    db_path = _checkpoint_db_path()
    _ensure_parent_dir(db_path)

    try:
        async with AsyncSqliteSaver.from_conn_string(db_path) as checkpointer:
            agent_executor, _, coach_system_prompt = build_coach_stack(checkpointer)
            app.state.agent_executor = agent_executor
            app.state.coach_system_prompt = coach_system_prompt
            app.state.reminder_executor = build_reminder_executor(checkpointer)
            yield
    finally:
        if digest_sched is not None:
            digest_sched.shutdown(wait=False)


app = FastAPI(title="减肥助手", lifespan=lifespan)

# 注册异常处理器
from app.common.exceptions import (
    AppException,
    app_exception_handler,
    general_exception_handler,
)

app.add_exception_handler(AppException, app_exception_handler)
app.add_exception_handler(Exception, general_exception_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_allow_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _mount_routers() -> None:
    from app.agents.checkin.router import router as checkin_router
    from app.agents.sms.router import router as sms_router
    from app.common.routers.chat import router as chat_router
    from app.common.routers.profile import router as profile_router

    app.include_router(chat_router)
    app.include_router(profile_router)
    app.include_router(checkin_router)
    app.include_router(sms_router)


_mount_routers()


@app.get("/")
@app.get("/api")
async def root():
    return {
        "message": "减肥助手 API",
        "mode": "full",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health")
async def health():
    """健康检查：包含数据库连通性检查"""
    from datetime import datetime, timezone
    from app.common.user_db import user_db_connection
    
    checks = {
        "status": "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "database": False,
    }
    
    # 检查数据库连通性
    try:
        async with user_db_connection() as db:
            await db.execute("SELECT 1")
        checks["database"] = True
    except Exception as e:
        checks["status"] = "degraded"
        checks["database_error"] = str(e)
    
    # 如果数据库不可用，返回 503
    if not checks["database"]:
        from fastapi.responses import JSONResponse
        return JSONResponse(status_code=503, content=checks)
    
    return checks


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8080")),
        reload=False,
    )
