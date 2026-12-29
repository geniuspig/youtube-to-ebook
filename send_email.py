"""
Optional Email Delivery Helper: Sends an already-built EPUB + HTML digest via Gmail SMTP.
Gracefully skips if GMAIL_ADDRESS or GMAIL_APP_PASSWORD is not configured.
"""

import os
import smtplib
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def is_gmail_configured():
    addr = os.getenv("GMAIL_ADDRESS", "").strip()
    pw = os.getenv("GMAIL_APP_PASSWORD", "").strip()
    return bool(addr and pw and "your_" not in addr.lower() and "your_" not in pw.lower())


def send_epub_email(epub_path, html_content, articles, issue_title=None, recipient_email=None):
    """Send the generated EPUB and HTML digest via Gmail SMTP. Returns True if sent."""
    if not is_gmail_configured():
        print("  ℹ 未配置 GMAIL_ADDRESS / GMAIL_APP_PASSWORD，跳过邮件发送（产物已本地归档）。")
        return False

    sender = os.getenv("GMAIL_ADDRESS").strip()
    password = os.getenv("GMAIL_APP_PASSWORD").strip()
    recipient = recipient_email or sender
    subject = issue_title or "YouTube 深度长文周刊"

    msg = MIMEMultipart("mixed")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient

    body = MIMEMultipart("alternative")
    plain_lines = [subject, "", "已附 EPUB 电子书，可直接导入微信读书 / Apple Books 阅读。", ""]
    for a in articles:
        plain_lines.append(f"- [{a.get('channel', '')}] {a.get('headline', a.get('title', ''))}")
        plain_lines.append(f"  原视频：{a.get('url', '')}")
    body.attach(MIMEText("\n".join(plain_lines), "plain", "utf-8"))
    body.attach(MIMEText(html_content, "html", "utf-8"))
    msg.attach(body)

    epub_file = Path(epub_path)
    with epub_file.open("rb") as f:
        part = MIMEBase("application", "epub+zip")
        part.set_payload(f.read())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", f'attachment; filename="{epub_file.name}"')
        msg.attach(part)

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as server:
            server.login(sender, password)
            server.sendmail(sender, recipient, msg.as_string())
        print(f"  ✓ 邮件已发送至 {recipient}")
        return True
    except Exception as exc:
        print(f"  ⚠ 邮件发送失败（不影响本地归档）: {exc}")
        return False
