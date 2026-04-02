import smtplib
import os
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

SMTP_SERVER   = os.environ.get("SMTP_SERVER",   "smtp-relay.brevo.com")
SMTP_PORT     = int(os.environ.get("SMTP_PORT", 587))
SMTP_USER     = os.environ.get("SMTP_USER",     "a223ea001@smtp-brevo.com")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "kqQKDASPOag84Ztv")
FROM_EMAIL    = os.environ.get("FROM_EMAIL",    "Refind <gattipellirohith07@gmail.com>")
SITE_URL      = os.environ.get("SITE_URL",      "https://yoursite.com")

STATUS_LABELS = {
    "submitted":    "Submitted",
    "under_review": "Under Review",
    "matched":      "Matched — Someone Found Your Item!",
    "resolved":     "Resolved",
    "closed":       "Closed",
}

def _send(to: str, subject: str, plain: str, html: str) -> dict:
    msg = MIMEMultipart("alternative")
    msg["From"]     = FROM_EMAIL
    msg["To"]       = to
    msg["Subject"]  = subject
    msg["Reply-To"] = "gattipellirohith07@gmail.com"
    msg.attach(MIMEText(plain, "plain"))
    msg.attach(MIMEText(html, "html"))
    try:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(msg["From"], [to], msg.as_string())
        return {"result": True, "message": "Email sent"}
    except Exception as e:
        return {"result": False, "message": str(e)}


def _base_html(body: str) -> str:
    return f"""
    <div style="font-family:sans-serif;max-width:520px;margin:auto;padding:32px;
                background:#FDFCF0;border-radius:12px;border:1px solid #EBE8D0">
      {body}
      <p style="color:#ccc;font-size:11px;margin-top:32px">&copy; 2026 ReFind. Helping communities reconnect.</p>
    </div>"""


def send_email(rmail: str, uid: str, title: str) -> dict:
    plain = (
        f"Your report for '{title}' was submitted successfully.\n"
        f"Tracking ID: {uid}\n\n"
        f"Track your item at: {SITE_URL}/track?id={uid}"
    )
    html = _base_html(f"""
      <h2 style="font-size:22px;color:#3D8B68;margin-bottom:4px">Item Submitted ✅</h2>
      <p style="color:#666;font-size:14px;margin-bottom:24px">Your report for <strong>{title}</strong> was received.</p>
      <div style="background:#fff;border:1px solid #EBE8D0;border-radius:10px;padding:20px;text-align:center;margin-bottom:24px">
        <p style="color:#aaa;font-size:11px;text-transform:uppercase;letter-spacing:2px;margin:0 0 8px">Tracking ID</p>
        <p style="font-size:32px;font-weight:700;color:#3D8B68;letter-spacing:6px;margin:0">{uid}</p>
      </div>
      <p style="color:#888;font-size:13px;margin-bottom:16px">Save this ID. Use it to check your report's status at any time:</p>
      <a href="{SITE_URL}/track?id={uid}"
         style="display:inline-block;padding:12px 24px;background:#3D8B68;color:#fff;border-radius:8px;text-decoration:none;font-weight:600;font-size:14px">
        Track My Item →
      </a>""")
    return _send(rmail, f"[ReFind] Lost Item Submitted – Tracking ID: {uid}", plain, html)


def send_status_email(
    owner_email: str,
    uid: str,
    title: str,
    new_status: str,
    finder_name: str = "",
    finder_contact: str = "",
) -> dict:
    label = STATUS_LABELS.get(new_status, new_status)
    finder_block = ""
    if finder_name:
        finder_block = f"""
      <div style="background:#fff;border:1px solid #EBE8D0;border-radius:10px;padding:16px;margin:16px 0">
        <p style="color:#aaa;font-size:11px;text-transform:uppercase;letter-spacing:1px;margin:0 0 6px">Finder Details</p>
        <p style="margin:2px 0;font-size:14px;color:#333"><strong>Name:</strong> {finder_name}</p>
        <p style="margin:2px 0;font-size:14px;color:#333"><strong>Contact:</strong> {finder_contact}</p>
      </div>"""

    plain = (
        f"Update for your lost item '{title}' (ID: {uid}).\n"
        f"New status: {label}\n\n"
        + (f"Finder: {finder_name} — {finder_contact}\n\n" if finder_name else "")
        + f"Track at: {SITE_URL}/track?id={uid}"
    )
    html = _base_html(f"""
      <h2 style="font-size:22px;color:#3D8B68;margin-bottom:4px">Status Update 🔔</h2>
      <p style="color:#666;font-size:14px;margin-bottom:16px">Your item <strong>{title}</strong> has a new status:</p>
      <div style="background:#fff;border:1px solid #EBE8D0;border-radius:10px;padding:20px;text-align:center;margin-bottom:16px">
        <p style="font-size:20px;font-weight:700;color:#3D8B68;margin:0">{label}</p>
      </div>
      {finder_block}
      <a href="{SITE_URL}/track?id={uid}"
         style="display:inline-block;padding:12px 24px;background:#3D8B68;color:#fff;border-radius:8px;text-decoration:none;font-weight:600;font-size:14px">
        View Full Status →
      </a>""")
    return _send(owner_email, f"[ReFind] Update on your item: {label}", plain, html)
