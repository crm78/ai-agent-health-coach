from langchain_openai import ChatOpenAI

from app.common.config import OPENAI_API_KEY, BASE_URL

llm = ChatOpenAI(
    model="qvq-max-2025-03-25",
    base_url=BASE_URL,
    api_key=OPENAI_API_KEY,
    temperature=0,
    timeout=60,
    max_retries=2,
    # 百炼等兼容接口下，QVQ 等模型要求走流式通道，否则易报
    # current user api does not support http call
    streaming=True,
)
