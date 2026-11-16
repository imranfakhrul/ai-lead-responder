"""HTML for the four emails the system sends: booking, did-not-book, lead reminder, owner alert.

One small rendering layer so the four look like one product, in each business's accent colour.
Email-client safe: tables, every style inline (Gmail strips <style>), no images, fonts or scripts.
Everything a lead or the AI wrote goes through html.escape, so lead input can never inject HTML.
The plain-text bodies stay in api.py, followups.py and reminders.py as the fallback.
"""

import html
import re
from urllib.parse import quote, urlparse

FONT = "-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
RED, RED_BG = "#B42318", "#FEF3F2"
HOT_LINE = "Urgent: this lead meets the hot-lead rule."
CHANNELS = {"whatsapp": "WhatsApp", "form": "Website form", "chat": "Website chat", "email": "Email"}


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def multiline(value) -> str:
    return esc(value).replace("\r\n", "\n").replace("\n", "<br>")


def safe_url(url: str | None) -> str | None:
    """Only http(s) links become hrefs; anything else (javascript:, data:, tel:) is dropped."""
    if not url or not isinstance(url, str):
        return None
    url = url.strip()
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc or re.search(r"[\s<>\"']", url):
        return None
    return url


def _tint(color: str, amount: float = 0.1) -> str:
    rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(c + (255 - c) * (1 - amount)):02X}" for c in rgb)


def _button(label: str, href: str, accent: str, primary: bool = True) -> str:
    bg = f"background:{accent};" if primary else "background:#FFFFFF;"
    color = "#FFFFFF" if primary else accent
    return (f'<td style="padding:0 8px 8px 0;"><table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>'
            f'<td bgcolor="{accent if primary else "#FFFFFF"}" style="{bg}border:1px solid {accent};border-radius:6px;">'
            f'<a href="{esc(href)}" style="display:inline-block;padding:11px 20px;font-family:{FONT};font-size:15px;'
            f'font-weight:600;color:{color};text-decoration:none;border-radius:6px;">{esc(label)}</a>'
            f'</td></tr></table></td>')


def _buttons(items: list[str]) -> str:
    if not items:
        return ""
    return ('<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 16px 0;"><tr>'
            + "".join(items) + "</tr></table>")


def _pill(text: str, color: str, bg: str) -> str:
    return (f'<span style="display:inline-block;padding:3px 10px;border-radius:999px;background:{bg};color:{color};'
            f'font-size:11px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;">{esc(text)}</span>')


def _banner(text: str) -> str:
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 20px 0;">'
            f'<tr><td style="background:{RED_BG};border:1px solid #FECDCA;border-radius:6px;padding:10px 14px;'
            f'font-size:14px;color:{RED};">{esc(text)}</td></tr></table>')


def _section(title: str) -> str:
    return (f'<p style="margin:24px 0 8px 0;font-size:12px;font-weight:700;letter-spacing:0.08em;'
            f'text-transform:uppercase;color:#6B6B66;">{esc(title)}</p>')


def _time_block(when: str, accent: str) -> str:
    """'Mon 16 Nov, 11:00 AM (New York time)' -> big date and time, smaller time zone under it."""
    main, _, zone = when.partition(" (")
    zone_html = f'<div style="margin-top:4px;font-size:14px;color:#6B6B66;">({esc(zone)}</div>' if zone else ""
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:0 0 20px 0;">'
            f'<tr><td style="background:{_tint(accent, 0.08)};border-left:4px solid {accent};border-radius:6px;'
            f'padding:16px 20px;"><div style="font-size:24px;font-weight:600;color:#1A1A1A;">{esc(main)}</div>'
            f'{zone_html}</td></tr></table>')


def _details(rows: list[tuple[str, str]]) -> str:
    cells = "".join(
        f'<tr><td valign="top" style="padding:8px 12px 8px 0;border-top:1px solid #EEEEEA;font-size:14px;color:#6B6B66;'
        f'width:35%;">{esc(k)}</td><td valign="top" style="padding:8px 0;border-top:1px solid #EEEEEA;font-size:14px;'
        f'color:#1A1A1A;">{multiline(v)}</td></tr>' for k, v in rows)
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{cells}</table>'


def lead_rows(lead: dict, channel: str | None = None, with_name: bool = False) -> list[tuple[str, str]]:
    rows = [("Name", lead.get("name") or "-")] if with_name else []
    rows += [("Phone", lead.get("phone") or "-"), ("Email", lead.get("email") or "-")]
    rows += [(k.replace("_", " ").capitalize(), str(v)) for k, v in lead.items()
             if k not in ("name", "phone", "email") and v]
    if channel:
        rows.append(("Channel", CHANNELS.get(channel, channel)))
    return rows


def _layout(business, status: str, headline: str, body: str, hot: bool = False) -> str:
    accent = business.brand_color
    urgent = _pill("Urgent", RED, RED_BG) if hot else ""
    gap = "&nbsp;&nbsp;" if hot else ""
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light">'
        f'<title>{esc(headline)}</title></head>'
        f'<body style="margin:0;padding:0;background:#F4F4F2;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="#F4F4F2" '
        f'style="background:#F4F4F2;"><tr><td align="center" style="padding:24px 12px;">'
        f'<table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" '
        f'style="width:100%;max-width:600px;background:#FFFFFF;border:1px solid #E5E5E0;border-radius:8px;'
        f'font-family:{FONT};color:#1A1A1A;"><tr><td style="padding:32px 24px;font-family:{FONT};">'
        f'<div style="font-size:12px;font-weight:700;letter-spacing:0.12em;text-transform:uppercase;color:{accent};'
        f'margin:0 0 10px 0;">{esc(business.name)}</div>'
        f'<div style="margin:0 0 16px 0;">{_pill(status, accent, _tint(accent, 0.12))}{gap}{urgent}</div>'
        f'<h1 style="margin:0 0 20px 0;font-size:22px;line-height:1.3;font-weight:600;color:#1A1A1A;">{esc(headline)}</h1>'
        f'{body}'
        f'</td></tr></table>'
        f'<p style="margin:16px 0 0 0;font-family:{FONT};font-size:12px;color:#8A8A85;">'
        f'Sent by the {esc(business.name)} lead responder</p>'
        f'</td></tr></table></body></html>')


def booking_html(business, word: str, lead: dict, channel: str, when: str, meet: str | None,
                 event_link: str | None, hot: bool) -> str:
    name = lead.get("name") or "New lead"
    accent = business.brand_color
    meet, event_link = safe_url(meet), safe_url(event_link)
    body = (_banner(HOT_LINE) if hot else "") + _time_block(when, accent)
    body += _buttons(([_button("Join Google Meet", meet, accent)] if meet else [])
                     + ([_button("Open in calendar", event_link, accent, primary=False)] if event_link else []))
    body += _section("Lead details") + _details(lead_rows(lead, channel))
    return _layout(business, "Booked", f"{name} booked a {word}", body, hot)


def reach_out_buttons(lead: dict, accent: str) -> list[str]:
    items = []
    phone = str(lead.get("phone") or "")
    digits = re.sub(r"\D", "", phone)
    if 7 <= len(digits) <= 15:
        plus = "+" if phone.strip().startswith("+") else ""
        items += [_button("Call", f"tel:{plus}{digits}", accent), _button("WhatsApp", f"https://wa.me/{digits}", accent, False)]
    mail = str(lead.get("email") or "").strip()
    if re.fullmatch(r"[^\s<>\"'@,;]+@[^\s<>\"'@,;]+\.[^\s<>\"'@,;]+", mail):
        items.append(_button("Email", "mailto:" + quote(mail, safe="@+.-_"), accent, False))
    return items


def _bubble(role: str, text: str, accent: str) -> str:
    lead_side = role == "lead"
    bg, align = ("#F1F1EE", "left") if lead_side else (_tint(accent, 0.14), "right")
    label = "Lead" if lead_side else "Agent"
    return (f'<tr><td align="{align}" style="padding:0 0 10px 0;"><table role="presentation" cellpadding="0" '
            f'cellspacing="0" border="0" style="max-width:85%;"><tr><td style="background:{bg};border-radius:8px;'
            f'padding:10px 14px;font-size:14px;line-height:1.45;color:#1A1A1A;text-align:left;">'
            f'<div style="font-size:11px;font-weight:700;letter-spacing:0.06em;text-transform:uppercase;color:#6B6B66;'
            f'margin:0 0 4px 0;">{label}</div>{multiline(text)}</td></tr></table></td></tr>')


def followup_html(business, lead: dict, channel: str, hot: bool, messages: list[tuple[str, str]]) -> str:
    name = lead.get("name") or "A lead"
    accent = business.brand_color
    body = (_banner(HOT_LINE) if hot else "")
    contact = "Reach out to them yourself." if lead.get("email") or lead.get("phone") else "They left no contact details"
    body += f'<p style="margin:0 0 16px 0;font-size:16px;">{contact}</p>'
    body += _buttons(reach_out_buttons(lead, accent))
    body += _section("Lead details") + _details(lead_rows(lead, channel))
    body += _section("What was said")
    body += ('<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">'
             + "".join(_bubble(role, text, accent) for role, text in messages) + "</table>")
    return _layout(business, "Did not book", f"{name} wrote but did not book", body, hot)


def reminder_html(business, word: str, headline: str, when: str, link: str | None, sentence: str) -> str:
    accent = business.brand_color
    link = safe_url(link)
    body = _time_block(when, accent)
    body += f'<p style="margin:0 0 20px 0;font-size:16px;line-height:1.5;">{esc(sentence)}</p>'
    body += _buttons([_button("Join Google Meet", link, accent)] if link else [])
    return _layout(business, "Reminder", headline, body)


def alert_html(business, summary: str, lead: dict, last_reply: str, run_url: str, hot: bool) -> str:
    accent = business.brand_color
    body = _banner("A person needs to reply")
    if hot:
        body += _banner(HOT_LINE)
    body += f'<p style="margin:0 0 8px 0;font-size:16px;line-height:1.5;">{multiline(summary)}</p>' if summary else ""
    body += _section("Lead details") + _details(lead_rows(lead, with_name=True))
    body += _section("Last reply sent")
    body += (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>'
             f'<td style="border-left:3px solid {accent};background:#F8F8F6;padding:10px 14px;font-size:14px;'
             f'line-height:1.45;color:#333333;">{multiline(last_reply or "-")}</td></tr></table>')
    url = safe_url(run_url)
    if url:
        body += (f'<p style="margin:20px 0 0 0;font-size:14px;"><a href="{esc(url)}" style="color:{accent};'
                 f'font-weight:600;">Open run log</a></p>')
    return _layout(business, "Needs a reply", f"{lead.get('name') or 'A lead'} needs a reply", body, hot)
