from langchain_core.tools import create_retriever_tool
from langgraph.prebuilt import create_react_agent

from app.agents.checkin.tools import checkin_tools
from app.agents.coach.prompts import get_coach_system_prompt
from app.agents.coach.tools import coach_only_tools
from app.common.llm import llm
from app.common.config import OPENAI_API_KEY
from app.rag import build_retriever


def build_coach_tool_list():
    """
    组装教练可用工具：教练专属 + 打卡工具（由本模块统一挂载，避免 coach.tools 反向依赖 checkin.agent）。
    """
    tools = list(coach_only_tools)
    tools.extend(checkin_tools)

    retriever = build_retriever()
    if retriever:
        rag_tool = create_retriever_tool(
            retriever=retriever,
            name="knowledge_base",
            description="搜索知识库，回答关于减肥健康相关的问题",
        )
        tools.append(rag_tool)
        print("已添加知识库工具")
        has_rag = True
    else:
        print("未添加知识库工具，将使用基础健康工具。")
        has_rag = False

    return tools, has_rag


def build_coach_executor(checkpointer, coach_tools, system_prompt: str):
    llm_with_tools = llm.bind_tools(coach_tools)
    return create_react_agent(
        model=llm_with_tools,
        tools=coach_tools,
        prompt=system_prompt,
        checkpointer=checkpointer,
    )


def build_coach_stack(checkpointer):
    """返回 (executor, tools, system_prompt_str) 供 lifespan 使用。"""
    tools, has_rag = build_coach_tool_list()
    prompt = get_coach_system_prompt(has_rag)
    executor = build_coach_executor(checkpointer, tools, prompt)
    return executor, tools, prompt
