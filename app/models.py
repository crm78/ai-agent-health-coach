# 定义请求体和响应体的模型
from pydantic import BaseModel
# 导入 Optional 类型，用于表示可选字段
from typing import Optional

# 定义用户提问的请求体模型
class Query(BaseModel):
    """用户提问的请求体"""
    query: str
    image_data: Optional[str] = None   # 图片的 URL 或 Base64 编码字符串
    thread_id: Optional[str] = None  # 线程 ID，用于保持上下文

# 定义 Agent 回答的响应体模型
class Answer(BaseModel):
    """Agent 回答的响应体"""
    answer: str


class ReminderQuery(BaseModel):
    """App 内打卡提醒查询请求体"""
    thread_id: str

# 作用：前端请求“今日是否需要提醒”时的入参模型

class ReminderStatus(BaseModel):
    """App 内打卡提醒状态响应体"""
    thread_id: str
    today: str
    has_check_in_today: bool
    need_reminder: bool
    today_check_in_count: int
    message: str

# 作用：后端统一返回提醒状态，前端可直接渲染（弹窗/卡片/红点）