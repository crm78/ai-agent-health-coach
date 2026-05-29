import smtplib
from email.header import Header
from email.mime.text import MIMEText
from typing import Tuple


def send_plain_email(
    from_addr: str,
    password: str,
    host: str,
    port: int,
    to_email: str,
    subject: str,
    content: str,
) -> Tuple[bool, str]:
    """通过 SMTP 发送纯文本邮件；失败时返回 (False, 错误信息)。"""
    # From/To 与 QQ SMTP 实测一致：纯邮箱用 Header(addr) 即可；带 charset 的 From 易被拒 550
    msg = MIMEText(content, "plain", "utf-8")
    msg["From"] = Header(from_addr)
    msg["To"] = Header(to_email)
    msg["Subject"] = Header(subject, "utf-8")
    try:
        # QQ 等服务商常见两种模式：
        # - 465: SSL 直连 (SMTP_SSL)
        # - 587: 明文连接后 STARTTLS 升级
        if int(port) == 465:
            with smtplib.SMTP_SSL(host, port, timeout=30) as server:
                server.login(from_addr, password)
                server.sendmail(from_addr, [to_email], msg.as_string())
        else:
            with smtplib.SMTP(host, port, timeout=30) as server:
                server.starttls()
                server.login(from_addr, password)
                server.sendmail(from_addr, [to_email], msg.as_string())
        return True, ""
    except Exception as e:
        return False, str(e)
