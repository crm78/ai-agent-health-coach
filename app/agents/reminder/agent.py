from langgraph.prebuilt import create_react_agent

from app.agents.reminder.prompts import REMINDER_SYSTEM_PROMPT
from app.agents.reminder.tools import reminder_tools
from app.common.llm import llm


def build_reminder_executor(checkpointer):
    return create_react_agent(
        model=llm.bind_tools(reminder_tools),
        tools=reminder_tools,
        prompt=REMINDER_SYSTEM_PROMPT,
        checkpointer=checkpointer,
    )
