"""
配置验证脚本 - 启动前检查必需的环境变量
"""
import os
import sys

# 必需的配置项
REQUIRED_CONFIGS = [
    ("OPENAI_API_KEY", "OpenAI API 密钥"),
    ("OPENAI_BASE_URL", "OpenAI API 基础 URL"),
]

# 可选配置项（缺失时给出警告）
OPTIONAL_CONFIGS = {
    "SMTP_HOST": "邮件提醒功能将不可用",
    "SMTP_PORT": "邮件提醒功能将不可用",
    "SMTP_USER": "邮件提醒功能将不可用",
    "SMTP_PASSWORD": "邮件提醒功能将不可用",
    "SPUG_TEMPLATE_URL": "短信验证码功能将不可用",
    "AMAP_API_KEY": "天气查询功能将不可用",
    "FRONTEND_ORIGINS": "前端跨域访问可能受限",
}

def validate_config():
    """验证配置，返回是否通过"""
    print("=" * 60)
    print("🔍 配置验证")
    print("=" * 60)
    
    # 检查必需配置
    missing = []
    for key, desc in REQUIRED_CONFIGS:
        value = os.getenv(key)
        if not value:
            missing.append(f"  ❌ {key} ({desc})")
        else:
            # 隐藏敏感信息
            display_value = value[:8] + "..." if len(value) > 8 else "***"
            print(f"  ✅ {key}: {display_value}")
    
    if missing:
        print("\n❌ 缺少必需的环境变量:")
        for m in missing:
            print(m)
        print("\n请在 .env 文件中配置以上环境变量")
        print("参考: .env.example")
        return False
    
    # 检查可选配置
    warnings = []
    for key, msg in OPTIONAL_CONFIGS.items():
        if not os.getenv(key):
            warnings.append(f"  ⚠️  {key}: {msg}")
    
    if warnings:
        print("\n⚠️  可选配置未设置:")
        for w in warnings:
            print(w)
    
    print("\n✅ 必需配置验证通过")
    print("=" * 60)
    return True

if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv()
    
    if not validate_config():
        sys.exit(1)
    
    print("✨ 配置验证完成，可以启动应用")
