from langgraph.prebuilt import create_react_agent

from app.agents.checkin.prompts import CHECKIN_SYSTEM_PROMPT
from app.agents.checkin.tools import checkin_tools
from app.common.llm import llm


def build_checkin_executor(checkpointer):
    """独立打卡智能体；checkpoint 使用 thread_id::checkin 命名空间由调用方配置。"""
    return create_react_agent(
        model=llm.bind_tools(checkin_tools),
        tools=checkin_tools,
        prompt=CHECKIN_SYSTEM_PROMPT,
        checkpointer=checkpointer,
    )
