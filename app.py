from flask import (
    Flask, render_template, request, redirect,
    url_for, jsonify, session, flash
)
from pymongo import MongoClient, TEXT, DESCENDING
from functools import wraps
import secrets
import string
import base64
import os
import re
from datetime import datetime, timezone, timedelta
from collections import Counter
from helper import send_email, send_status_email
from theme import init_theme

# ── Load .env if present ───────────────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

app = Flask(__name__)
app.jinja_env.globals.update(zip=zip)
init_theme(app)
app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(32))

# ── Config ─────────────────────────────────────────────────────────────────────
MONGO_URI      = os.environ.get("MONGO_URI", "mongodb+srv://rohith:123rohith@cluster0.jiht53o.mongodb.net/?appName=Cluster0")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin1234")
MAX_IMAGE_BYTES = 5 * 1024 * 1024   # 5 MB
PAGE_SIZE      = 12                  # items per page on /found

CATEGORIES = ["Electronics", "Clothing", "Bags", "Keys", "Documents", "Jewellery", "Sports", "Other"]

STATUS_META = {
    "submitted":    {"label": "Submitted",    "color": "blue",   "icon": "📋", "step": 1},
    "under_review": {"label": "Under Review", "color": "yellow", "icon": "🔍", "step": 2},
    "matched":      {"label": "Matched",      "color": "orange", "icon": "🔗", "step": 3},
    "resolved":     {"label": "Resolved",     "color": "green",  "icon": "✅", "step": 4},
    "closed":       {"label": "Closed",       "color": "gray",   "icon": "🔒", "step": 5},
}

# ── Simple in-process rate limiter ─────────────────────────────────────────────
_rate_store: dict = {}   # {ip: [datetime, ...]}

def _is_rate_limited(ip: str, max_req: int = 3, window_sec: int = 3600) -> bool:
    """Return True if ip has exceeded max_req submissions in window_sec seconds."""
    now    = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=window_sec)
    hits   = [t for t in _rate_store.get(ip, []) if t > cutoff]
    _rate_store[ip] = hits
    if len(hits) >= max_req:
        return True
    _rate_store[ip] = hits + [now]
    return False

# ── Database ───────────────────────────────────────────────────────────────────
client     = MongoClient(MONGO_URI)
db         = client["items"]
lost_items = db["lost_items"]

# Text index for full-text search (idempotent)
try:
    lost_items.create_index([("item_name", TEXT), ("description", TEXT), ("location", TEXT)])
    lost_items.create_index([("uuid", 1)], unique=True)
    lost_items.create_index([("contact", 1)])
    lost_items.create_index([("status", 1)])
    lost_items.create_index([("category", 1)])
except Exception:
    pass

# ── Helpers ────────────────────────────────────────────────────────────────────
def generate_uid(length=6):
    chars = string.ascii_letters + string.digits
    return "".join(secrets.choice(chars) for _ in range(length))

def sanitise(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text).strip()

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login"))
        return f(*args, **kwargs)
    return decorated

def get_client_ip() -> str:
    return request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()

# ── Public routes ──────────────────────────────────────────────────────────────
@app.route("/")
def home():
    total  = lost_items.count_documents({})
    solved = lost_items.count_documents({"status": "resolved"})
    recent = list(lost_items.find({}, {"img": 0}).sort("_id", DESCENDING).limit(3))
    return render_template("home.html", total=total, solved=solved, recent=recent,
                           STATUS_META=STATUS_META)


@app.route("/lost")
def report():
    return render_template("lost.html", categories=CATEGORIES)


@app.route("/found")
def found():
    q        = sanitise(request.args.get("q", ""))
    category = request.args.get("category", "")
    status_f = request.args.get("status", "")
    page     = max(1, int(request.args.get("page", 1) or 1))

    query = {}
    if q:
        query["$text"] = {"$search": q}
    if category:
        query["category"] = category
    if status_f:
        query["status"] = status_f

    total_items = lost_items.count_documents(query)
    total_pages = max(1, (total_items + PAGE_SIZE - 1) // PAGE_SIZE)
    page        = min(page, total_pages)
    skip        = (page - 1) * PAGE_SIZE

    items = list(
        lost_items.find(query, {"img": 0})
                  .sort("_id", DESCENDING)
                  .skip(skip)
                  .limit(PAGE_SIZE)
    )
    return render_template(
        "found.html",
        items=items,
        q=q,
        category=category,
        status_f=status_f,
        categories=CATEGORIES,
        STATUS_META=STATUS_META,
        page=page,
        total_pages=total_pages,
        total_items=total_items,
    )


@app.route("/add-lost", methods=["POST"])
def add_lost():
    ip = get_client_ip()
    if _is_rate_limited(ip):
        return render_template("lost.html", categories=CATEGORIES,
                               error="Too many submissions from your IP. Please try again later.")

    title       = sanitise(request.form.get("title", ""))
    location    = sanitise(request.form.get("location", ""))
    date        = request.form.get("date", "").strip()
    description = sanitise(request.form.get("desc", ""))
    contact     = sanitise(request.form.get("contact", "")).lower()
    category    = request.form.get("category", "Other")
    image_file  = request.files.get("imgs")

    if not all([title, location, date, contact, image_file]):
        return render_template("lost.html", categories=CATEGORIES,
                               error="Please fill in all required fields.")

    if category not in CATEGORIES:
        category = "Other"

    img_bytes = image_file.read()
    if len(img_bytes) > MAX_IMAGE_BYTES:
        return render_template("lost.html", categories=CATEGORIES,
                               error="Image must be under 5 MB.")

    encoded_img = base64.b64encode(img_bytes).decode("utf-8")

    if lost_items.find_one({"contact": contact}):
        return render_template("lost.html", categories=CATEGORIES,
                               error="An item has already been submitted with this email address.")

    uid = generate_uid(6)
    while lost_items.find_one({"uuid": uid}):
        uid = generate_uid(6)

    item = {
        "item_name":   title,
        "location":    location,
        "date":        date,
        "description": description,
        "contact":     contact,
        "category":    category,
        "uuid":        uid,
        "img":         encoded_img,
        "status":      "submitted",
        "created_at":  datetime.now(timezone.utc),
        "history":     [{"status": "submitted", "note": "Item submitted by owner.",
                         "at": datetime.now(timezone.utc).isoformat()}],
    }
    lost_items.insert_one(item)
    send_email(rmail=contact, uid=uid, title=title)

    return redirect(url_for("submit_success", uid=uid))


@app.route("/submit-success")
def submit_success():
    uid = request.args.get("uid", "")
    return render_template("submit-success.html", uid=uid)


@app.route("/item/<uid>")
def item(uid):
    doc = lost_items.find_one({"uuid": uid})
    if not doc:
        return render_template("404.html"), 404
    status_info = STATUS_META.get(doc.get("status", "submitted"), STATUS_META["submitted"])
    return render_template("view-item.html", img=doc["img"], item=doc,
                           status_info=status_info, STATUS_META=STATUS_META)


@app.route("/track")
def track():
    uid    = request.args.get("id", "").strip()
    result = error = None
    if uid:
        doc = lost_items.find_one({"uuid": uid},
                                  {"status": 1, "item_name": 1, "date": 1,
                                   "location": 1, "history": 1})
        if doc:
            status = doc.get("status", "submitted")
            result = {
                "uid":         uid,
                "status":      status,
                "item_name":   doc.get("item_name", ""),
                "date":        doc.get("date", ""),
                "location":    doc.get("location", ""),
                "history":     doc.get("history", []),
                "status_info": STATUS_META.get(status, STATUS_META["submitted"]),
                "all_steps":   STATUS_META,
            }
        else:
            error = "No item found with that tracking ID."
    return render_template("track.html", result=result, error=error, uid=uid)


# ── "I Found It" workflow ──────────────────────────────────────────────────────
@app.route("/report-found/<uid>", methods=["GET", "POST"])
def report_found(uid):
    doc = lost_items.find_one({"uuid": uid}, {"img": 0})
    if not doc:
        return render_template("404.html"), 404

    if doc.get("status") in ("resolved", "closed"):
        return render_template("report-found.html", item=doc,
                               error="This item has already been resolved or closed.")

    if request.method == "POST":
        finder_name     = sanitise(request.form.get("finder_name", ""))
        finder_contact  = sanitise(request.form.get("finder_contact", "")).lower()
        finder_location = sanitise(request.form.get("finder_location", ""))
        note            = sanitise(request.form.get("note", ""))

        if not all([finder_name, finder_contact, finder_location]):
            return render_template("report-found.html", item=doc,
                                   error="Please fill in all required fields.")

        history_entry = {
            "status": "matched",
            "note":   f"Finder: {finder_name} ({finder_contact}) — Found at: {finder_location}. Note: {note}",
            "at":     datetime.now(timezone.utc).isoformat(),
        }
        lost_items.update_one(
            {"uuid": uid},
            {"$set": {"status": "matched"},
             "$push": {"history": history_entry}}
        )
        send_status_email(
            owner_email=doc["contact"],
            uid=uid,
            title=doc["item_name"],
            new_status="matched",
            finder_name=finder_name,
            finder_contact=finder_contact,
        )
        return redirect(url_for("found_success", uid=uid))

    return render_template("report-found.html", item=doc)


@app.route("/found-success/<uid>")
def found_success(uid):
    return render_template("found-success.html", uid=uid)


# ── JSON API ───────────────────────────────────────────────────────────────────
@app.route("/api/track")
def api_track():
    uid = request.args.get("id", "").strip()
    doc = lost_items.find_one({"uuid": uid}, {"status": 1, "item_name": 1})
    if not doc:
        return jsonify({"found": False, "message": "ID not found"}), 404
    status = doc.get("status", "submitted")
    return jsonify({
        "found":     True,
        "status":    status,
        "label":     STATUS_META.get(status, {}).get("label", status),
        "item_name": doc.get("item_name", ""),
    })


@app.route("/api/stats")
def api_stats():
    counts = {s: lost_items.count_documents({"status": s}) for s in STATUS_META}
    counts["total"] = lost_items.count_documents({})
    return jsonify(counts)


# ── Admin ──────────────────────────────────────────────────────────────────────
@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    error = None
    if request.method == "POST":
        if request.form.get("password") == ADMIN_PASSWORD:
            session["admin"] = True
            return redirect(url_for("admin_dashboard"))
        error = "Incorrect password."
    return render_template("admin/login.html", error=error)


@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("home"))


@app.route("/admin")
@admin_required
def admin_dashboard():
    status_f = request.args.get("status", "")
    category = request.args.get("category", "")
    q        = sanitise(request.args.get("q", ""))
    page     = max(1, int(request.args.get("page", 1) or 1))

    query = {}
    if status_f:
        query["status"] = status_f
    if category:
        query["category"] = category
    if q:
        query["$text"] = {"$search": q}

    total_items = lost_items.count_documents(query)
    total_pages = max(1, (total_items + 20 - 1) // 20)
    page        = min(page, total_pages)
    skip        = (page - 1) * 20

    items  = list(lost_items.find(query, {"img": 0}).sort("_id", DESCENDING).skip(skip).limit(20))
    counts = {s: lost_items.count_documents({"status": s}) for s in STATUS_META}
    counts["total"] = lost_items.count_documents({})

    return render_template(
        "admin/dashboard.html",
        items=items,
        counts=counts,
        STATUS_META=STATUS_META,
        categories=CATEGORIES,
        status_f=status_f,
        category=category,
        q=q,
        page=page,
        total_pages=total_pages,
        total_items=total_items,
    )


@app.route("/admin/stats")
@admin_required
def admin_stats():
    """Analytics page — category breakdown, daily submissions, resolution rate."""
    all_docs = list(lost_items.find({}, {"status": 1, "category": 1, "created_at": 1}))

    # Status counts
    status_counts = {s: 0 for s in STATUS_META}
    for doc in all_docs:
        s = doc.get("status", "submitted")
        if s in status_counts:
            status_counts[s] += 1

    # Category breakdown
    cat_counter = Counter(doc.get("category", "Other") for doc in all_docs)
    cat_labels  = list(cat_counter.keys())
    cat_values  = [cat_counter[k] for k in cat_labels]

    # Daily submissions — last 30 days
    today   = datetime.now(timezone.utc).date()
    day_map = {str(today - timedelta(days=i)): 0 for i in range(29, -1, -1)}
    for doc in all_docs:
        created = doc.get("created_at")
        if isinstance(created, datetime):
            key = str(created.date())
            if key in day_map:
                day_map[key] += 1
    day_labels = list(day_map.keys())
    day_values = list(day_map.values())

    total    = len(all_docs)
    resolved = status_counts.get("resolved", 0)
    rate     = round((resolved / total * 100) if total else 0, 1)

    return render_template(
        "admin/stats.html",
        status_counts=status_counts,
        STATUS_META=STATUS_META,
        cat_labels=cat_labels,
        cat_values=cat_values,
        day_labels=day_labels,
        day_values=day_values,
        total=total,
        resolved=resolved,
        rate=rate,
    )


@app.route("/admin/item/<uid>")
@admin_required
def admin_item(uid):
    doc = lost_items.find_one({"uuid": uid})
    if not doc:
        return render_template("404.html"), 404
    status_info = STATUS_META.get(doc.get("status", "submitted"), STATUS_META["submitted"])
    return render_template("admin/item.html", item=doc, img=doc["img"],
                           STATUS_META=STATUS_META, status_info=status_info)


@app.route("/admin/update-status/<uid>", methods=["POST"])
@admin_required
def admin_update_status(uid):
    new_status = request.form.get("status", "")
    note       = sanitise(request.form.get("note", ""))

    if new_status not in STATUS_META:
        flash("Invalid status.", "error")
        return redirect(url_for("admin_item", uid=uid))

    doc = lost_items.find_one({"uuid": uid}, {"contact": 1, "item_name": 1, "status": 1})
    if not doc:
        return render_template("404.html"), 404

    history_entry = {
        "status": new_status,
        "note":   note or f"Status updated to {STATUS_META[new_status]['label']} by admin.",
        "at":     datetime.now(timezone.utc).isoformat(),
    }
    lost_items.update_one(
        {"uuid": uid},
        {"$set": {"status": new_status},
         "$push": {"history": history_entry}}
    )
    send_status_email(
        owner_email=doc["contact"],
        uid=uid,
        title=doc["item_name"],
        new_status=new_status,
    )

    flash(f"Status updated to '{STATUS_META[new_status]['label']}'.", "success")
    return redirect(url_for("admin_item", uid=uid))


@app.route("/admin/delete/<uid>", methods=["POST"])
@admin_required
def admin_delete(uid):
    lost_items.delete_one({"uuid": uid})
    flash("Item deleted.", "success")
    return redirect(url_for("admin_dashboard"))


# ── Error handlers ─────────────────────────────────────────────────────────────
@app.errorhandler(404)
def not_found(e):
    return render_template("404.html"), 404


# ── Theme update route (admin only) ────────────────────────────────────────────
@app.route("/admin/update-theme", methods=["POST"])
@admin_required
def admin_update_theme():
    """Receive colour overrides from the in-browser theme editor, write to theme.json."""
    import json as _json

    THEME_PATH = os.path.join(os.path.dirname(__file__), "theme.json")
    allowed_keys = {
        "primary", "primary_dark", "primary_light", "primary_pale",
        "primary_faint", "bg_page", "bg_surface", "bg_muted",
        "text_heading", "text_body", "text_muted", "text_faint", "border",
    }

    try:
        updates = request.get_json(force=True) or {}
    except Exception:
        return jsonify({"ok": False, "error": "Invalid JSON"}), 400

    # Validate hex colours
    import re as _re
    for k, v in updates.items():
        if k not in allowed_keys:
            return jsonify({"ok": False, "error": f"Unknown key: {k}"}), 400
        if not _re.match(r'^#[0-9A-Fa-f]{6}$', str(v)):
            return jsonify({"ok": False, "error": f"Invalid colour: {v}"}), 400

    try:
        with open(THEME_PATH, "r", encoding="utf-8") as f:
            theme_data = _json.load(f)

        theme_data.setdefault("colors", {}).update(updates)

        with open(THEME_PATH, "w", encoding="utf-8") as f:
            _json.dump(theme_data, f, indent=2, ensure_ascii=False)

        # Bust the theme cache
        from theme import _theme_cache
        _theme_cache.clear()

        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", debug=os.environ.get("FLASK_DEBUG", "0") == "1")
