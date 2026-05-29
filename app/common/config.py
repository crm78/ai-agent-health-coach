import os
from dotenv import load_dotenv

load_dotenv()


def _env_str(key: str, default: str = "") -> str:
    """读取环境变量并去掉首尾空白；若整段被引号包裹则去掉引号（避免 .env 里写成 KEY=\"url\" 时把引号读进值）。"""
    raw = os.getenv(key, default)
    if raw is None:
        return ""
    s = str(raw).strip()
    if len(s) >= 2 and s[0] in "\"'" and s[0] == s[-1]:
        s = s[1:-1].strip()
    return s


OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
BASE_URL = os.getenv("BASE_URL")

AMAP_API_KEY = os.getenv("AMAP_API_KEY") or ""

# 打卡提醒邮件（SMTP）
SMTP_HOST = os.getenv("SMTP_HOST")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD")
SMTP_FROM = os.getenv("SMTP_FROM") or SMTP_USER

# Spug 短信（push.spug.cc 模板推送：JSON 体为 targets / code / name，成功时响应 {"code":0,...}）
SPUG_TEMPLATE_URL = _env_str("SPUG_TEMPLATE_URL")
SPUG_API_TOKEN = _env_str("SPUG_API_TOKEN")
SPUG_SMS_APP_NAME = _env_str("SPUG_SMS_APP_NAME") or "小减"

# 验证码加盐（生产环境务必设置）
SMS_CODE_PEPPER = os.getenv("SMS_CODE_PEPPER", "change-me-sms-dev-pepper")
# 验证码有效时长（分钟，1～30），可用环境变量 SMS_CODE_TTL_MINUTES 覆盖
def _sms_code_ttl_minutes() -> int:
    try:
        v = int(os.getenv("SMS_CODE_TTL_MINUTES", "1"))
    except ValueError:
        v = 1
    return max(1, min(30, v))


SMS_CODE_TTL_MINUTES = _sms_code_ttl_minutes()


def smtp_configured() -> bool:
    return bool(SMTP_HOST and SMTP_USER and SMTP_PASSWORD)


def amap_configured() -> bool:
    return bool(AMAP_API_KEY)


def spug_configured() -> bool:
    return bool(SPUG_TEMPLATE_URL)


# 智谱AI 专用配置（用于图片分析等视觉模型）
ZHISHI_API_KEY = os.getenv("ZHISHI_API_KEY")
ZHISHI_BASE_URL = os.getenv("ZHISHI_BASE_URL") or "https://open.bigmodel.cn/api/paas/v4"

if not OPENAI_API_KEY:
    print("警告：OPENAI_API_KEY 未设置，文本模型可能无法使用")
if not BASE_URL:
    print("警告：BASE_URL 未设置，文本模型可能无法使用")
if not AMAP_API_KEY:
    print("警告：AMAP_API_KEY 未设置，天气查询工具将不可用")
