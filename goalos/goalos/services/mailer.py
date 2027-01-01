"""发信。配置了 QQ SMTP 就用授权码寄出，发件显示名为项目名；否则再试 HTTP API。都没有则只入 Redis 队列。"""

from __future__ import annotations

import asyncio
import html
import logging
import re
import smtplib
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any

import httpx

from goalos.config import settings
from goalos.life_goals.cycle_diff import tighten_chapter_spacing
from goalos.queue.redis_streams import redis_queue

log = logging.getLogger("goalos.mailer")


def smtp_configured() -> bool:
    user = (settings.smtp_user or "").strip()
    password = (settings.smtp_password or "").strip()
    return "@" in user and bool(password)


def render_mail_html(text: str, *, title: str = "") -> str:
    """QQ 邮箱能留下的是内联样式和表格宽度。正文铺满阅读区，不再居中成窄卡片。"""
    plain = tighten_chapter_spacing(text)
    parts: list[str] = []
    chapter = ""
    event_no = 0
    first_heading = True
    first_event = True
    list_items: list[str] = []
    source_lines: list[str] = []

    def esc(value: str) -> str:
        return html.escape(value, quote=True)

    def flush_list() -> None:
        if not list_items:
            return
        inner = "".join(
            f'<div style="margin:0;padding:3px 0;font-size:15px;line-height:1.75;color:#1F1E1A;">{item}</div>'
            for item in list_items
        )
        parts.append(
            '<div style="width:100%;margin:6px 0 12px;padding:12px 14px;background:#F7F4EE;'
            f'border-radius:8px;box-sizing:border-box;">{inner}</div>'
        )
        list_items.clear()

    def flush_sources() -> None:
        if not source_lines:
            return
        parts.append(
            '<div style="width:100%;margin:10px 0 8px;padding:8px 12px;background:#F5F2EB;border-radius:6px;'
            'box-sizing:border-box;font-size:12px;line-height:1.6;color:#5C574E;">'
            f'{"".join(source_lines)}</div>'
        )
        source_lines.clear()

    for raw in plain.split("\n"):
        line = raw.strip()
        if not line:
            continue
        heading = re.match(r"^[一二三四五六七八九十]+[、.．]\s*.+$", line)
        if heading:
            flush_list()
            flush_sources()
            if "事件详述" in line or "逐条" in line:
                chapter = "detail"
                event_no = 0
                first_event = True
            elif "事件列表" in line:
                chapter = "list"
            elif "上周对比" in line or "延续" in line:
                chapter = "compare"
            else:
                chapter = ""
            if first_heading:
                style = "margin:8px 0 8px;padding-top:0;border-top:none;"
            else:
                style = "margin:26px 0 8px;padding-top:12px;border-top:1px solid #E2DDD2;"
            parts.append(
                f'<h3 style="{style}font-size:17px;font-weight:600;line-height:1.45;color:#1F1E1A;">{esc(line)}</h3>'
            )
            first_heading = False
            continue
        item = re.match(r"^(\d+)[.、．]\s*(.+)$", line)
        if item and chapter == "list":
            list_items.append(esc(item.group(2)))
            continue
        if item and chapter == "detail":
            flush_list()
            flush_sources()
            event_no += 1
            if first_event:
                box = "margin:6px 0 8px;padding-top:0;border-top:none;"
            else:
                box = "margin:18px 0 8px;padding-top:14px;border-top:1px solid #E2DDD2;"
            first_event = False
            parts.append(
                f'<p style="{box}font-size:16px;font-weight:600;line-height:1.45;color:#1F1E1A;">'
                f'<span style="color:#1F4E3D;font-family:Consolas,monospace;margin-right:10px;">{event_no}</span>'
                f"{esc(item.group(2))}</p>"
            )
            continue
        link = re.match(r"^(来源|链接)[:：]\s*(.+)$", line)
        if link:
            flush_list()
            kind, rest = link.group(1), link.group(2).strip().rstrip("。")
            if rest.lower().startswith("http"):
                href = esc(rest)
                source_lines.append(
                    f'<div style="margin:0;">链接：<a href="{href}" style="color:#1F4E3D;word-break:break-all;">{href}</a></div>'
                )
            else:
                source_lines.append(f'<div style="margin:0;">{esc(kind)}：{esc(rest)}</div>')
            continue
        flush_list()
        flush_sources()
        margin = "4px 0 12px" if chapter == "compare" else "10px 0"
        parts.append(
            f'<p style="margin:{margin};font-size:15.5px;line-height:1.85;color:#1F1E1A;">{esc(line)}</p>'
        )
    flush_list()
    flush_sources()
    title_html = ""
    if title.strip():
        title_html = (
            '<h1 style="margin:0 0 16px;font-size:22px;font-weight:600;line-height:1.35;color:#1F1E1A;">'
            f"{esc(title.strip())}</h1>"
        )
    body = "".join(parts) or f'<p style="font-size:15.5px;line-height:1.85;color:#1F1E1A;">{esc(plain)}</p>'
    # QQ 网页版会忽略 div 的 max-width，却认表格的 width=100%。外层不再留左右底色边。
    return (
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width,initial-scale=1"></head>'
        '<body style="margin:0;padding:0;width:100%;background:#F4F1EA;">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" '
        'style="width:100%;min-width:100%;border-collapse:collapse;background:#FCFBF8;">'
        "<tr><td style=\"padding:24px 28px 36px;font-family:'PingFang SC','Microsoft YaHei',sans-serif;"
        f'color:#1F1E1A;">{title_html}{body}</td></tr></table></body></html>'
    )


def _send_smtp(*, to: str, subject: str, text: str) -> None:
    user = (settings.smtp_user or "").strip()
    password = (settings.smtp_password or "").strip()
    visible = (settings.smtp_from_name or settings.app_name or "GoalOS").strip() or "GoalOS"
    plain = tighten_chapter_spacing(text)[:8000]
    message = EmailMessage()
    message["From"] = formataddr((visible, user))
    message["To"] = to
    message["Subject"] = subject[:180]
    message.set_content(plain)
    message.add_alternative(render_mail_html(plain, title=subject[:180])[:60000], subtype="html")
    host = (settings.smtp_host or "smtp.qq.com").strip()
    port = int(settings.smtp_port or 465)
    if settings.smtp_ssl or port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20) as client:
            client.login(user, password)
            client.send_message(message)
        return
    with smtplib.SMTP(host, port, timeout=20) as client:
        client.starttls()
        client.login(user, password)
        client.send_message(message)


def mail_enabled_for(prefs: dict[str, Any] | None) -> bool:
    """SMTP 已配置且用户没有明确关闭时，结果要同时发到邮箱。"""
    if not smtp_configured():
        return False
    if not isinstance(prefs, dict) or "mail_enabled" not in prefs:
        return True
    return bool(prefs.get("mail_enabled"))


def _same_mailbox(left: str, right: str) -> bool:
    return left.strip().lower() == right.strip().lower()


def _notify_address(user: Any, goal: Any) -> str:
    """收件人是用户填写的提醒邮箱，没填则用注册邮箱。发件账号不能当作收件人。"""
    goal_prefs = {}
    if goal is not None:
        raw = (getattr(goal, "life_config", None) or {}).get("preferences")
        if isinstance(raw, dict):
            goal_prefs = raw
    user_prefs = getattr(user, "preferences", None)
    if not isinstance(user_prefs, dict):
        user_prefs = {}
    sender = (settings.smtp_user or "").strip()
    for raw in (user_prefs.get("notify_email"), goal_prefs.get("notify_email"), getattr(user, "email", "")):
        address = str(raw or "").strip()
        if "@" not in address or _same_mailbox(address, sender):
            continue
        return address
    return ""


async def deliver_mailbox(session: Any, *, user_id: str, goal: Any, subject: str, text: str) -> dict[str, Any]:
    """收件箱已经写好之后，再给对应邮箱发同一份。失败不影响收件箱。"""
    from goalos.db.models import UserRow

    if goal is not None and (getattr(goal, "life_config", None) or {}).get("delivery", {}).get("channel") not in {"email", "both"}:
        return {"sent": False, "reason": "not_subscribed"}
    user = await session.get(UserRow, user_id)
    prefs = user.preferences if user and isinstance(user.preferences, dict) else {}
    if not mail_enabled_for(prefs):
        return {"sent": False, "reason": "mail_disabled"}
    address = _notify_address(user, goal)
    if not address:
        log.info("mail skipped, recipient missing or same as sender user=%s", user_id)
        return {"sent": False, "reason": "recipient_is_sender_or_empty"}
    try:
        return await send_notice(to=address, subject=subject, text=text)
    except Exception:
        log.exception("mail copy failed user=%s subject=%s", user_id, subject[:80])
        return {"sent": False, "reason": "send_failed"}


async def send_notice(*, to: str, subject: str, text: str) -> dict[str, Any]:
    address = (to or "").strip()
    sender = (settings.smtp_user or "").strip()
    if "@" not in address:
        return {"sent": False, "reason": "no_address"}
    if sender and _same_mailbox(address, sender):
        log.info("mail refused, recipient is the sender subject=%s", subject[:80])
        return {"sent": False, "reason": "recipient_is_sender"}
    payload = {"to": address, "subject": subject[:180], "text": text[:8000]}
    try:
        redis_queue.enqueue_mail(payload)
    except Exception:
        log.warning("mail queue skipped to=%s subject=%s", address, payload["subject"])
    if smtp_configured():
        await asyncio.to_thread(_send_smtp, to=address, subject=payload["subject"], text=payload["text"])
        log.info("mail sent via smtp to=%s subject=%s", address, payload["subject"])
        return {"sent": True, "via": "smtp", "queued": True}
    url = (settings.mail_api_url or "").strip()
    if not url:
        log.info("mail queued only (SMTP and GOALOS_MAIL_API_URL empty) to=%s subject=%s", address, subject)
        return {"sent": False, "reason": "mail_unconfigured", "queued": True}
    headers = {"Content-Type": "application/json"}
    if settings.mail_api_key:
        headers["Authorization"] = f"Bearer {settings.mail_api_key}"
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(url, json=payload, headers=headers)
        response.raise_for_status()
    return {"sent": True, "via": "http", "queued": True}
