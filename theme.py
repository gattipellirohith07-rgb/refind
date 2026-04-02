"""
theme.py — Reads .colors for three base values (PRIMARY, SECONDARY, ACCENT),
derives a full harmonious palette using pure color math, and injects CSS
custom properties into every Jinja2 template via a Flask context processor.

.colors format (no quotes, no # prefix required, case-insensitive keys):
    PRIMARY   = FA1209
    SECONDARY = 2C5F8A
    ACCENT    = D97B3A

Usage in app.py:
    from theme import init_theme
    init_theme(app)

Templates receive:
    {{ css_vars }}         <- full :root block + utility classes
    {{ theme.primary }}   <- raw hex string of the base primary color
"""

import os

_COLORS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".colors")

_DEFAULTS = {
    "primary":   "3D8B68",
    "secondary": "2C5F8A",
    "accent":    "D97B3A",
}


# ── .colors parser ────────────────────────────────────────────────────────────

def _parse_dot_colors():
    result = dict(_DEFAULTS)

    if not os.path.exists(_COLORS_PATH):
        return result

    with open(_COLORS_PATH, "r", encoding="utf-8") as f:
        lines = f.readlines()

    for line in lines:
        stripped = line.strip()

        # Skip blank lines and pure comment lines (no = present)
        if not stripped or "=" not in stripped:
            continue

        key_part, _, val_part = stripped.partition("=")
        key = key_part.strip().lower()

        if key not in ("primary", "secondary", "accent"):
            continue

        # Remove leading # and take only the first token (drops inline comments)
        val = val_part.strip().lstrip("#")
        tokens = val.split()
        if not tokens:
            continue
        val = tokens[0].lstrip("#")

        # Expand 3-char shorthand to 6-char
        if len(val) == 3:
            val = val[0]*2 + val[1]*2 + val[2]*2

        val = val[:6]

        # Validate hex
        try:
            int(val, 16)
        except ValueError:
            continue

        if len(val) == 6:
            result[key] = val.upper()

    return result


# ── Color math ────────────────────────────────────────────────────────────────

def _to_rgb(hex6):
    """'FA1209' -> (250, 18, 9)"""
    h = hex6.strip().lstrip("#").upper()
    if len(h) == 3:
        h = h[0]*2 + h[1]*2 + h[2]*2
    h = h[:6].zfill(6)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _to_hex(r, g, b):
    r = max(0, min(255, int(round(r))))
    g = max(0, min(255, int(round(g))))
    b = max(0, min(255, int(round(b))))
    return "#{:02X}{:02X}{:02X}".format(r, g, b)


def _lighten(hex6, amount):
    """Mix toward white by amount (0=unchanged, 1=white)."""
    r, g, b = _to_rgb(hex6)
    return _to_hex(
        r + (255 - r) * amount,
        g + (255 - g) * amount,
        b + (255 - b) * amount,
    )


def _darken(hex6, amount):
    """Mix toward black by amount (0=unchanged, 1=black)."""
    r, g, b = _to_rgb(hex6)
    return _to_hex(
        r * (1 - amount),
        g * (1 - amount),
        b * (1 - amount),
    )


def _luminance(hex6):
    r, g, b = _to_rgb(hex6)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


def _on_color(hex6):
    """Return the best readable foreground: white or near-black."""
    return "#FFFFFF" if _luminance(hex6) < 0.50 else "#111111"


def _scale(hex6):
    """5-step scale: faint (lightest) → pale → base → dark (darkest)."""
    return {
        "base":  "#" + hex6,
        "dark":  _darken(hex6, 0.22),
        "light": _lighten(hex6, 0.26),
        "pale":  _lighten(hex6, 0.56),
        "faint": _lighten(hex6, 0.83),
    }


def _surfaces(hex6):
    """
    Derive neutral bg_page / bg_surface / bg_muted / border from the primary hue
    by heavy desaturation + lightening. Keeps a whisper of brand color.
    """
    r, g, b = _to_rgb(hex6)
    grey = 0.299 * r + 0.587 * g + 0.114 * b

    def ds(sat, white):
        nr = r + (grey - r) * (1 - sat)
        ng = g + (grey - g) * (1 - sat)
        nb = b + (grey - b) * (1 - sat)
        return _to_hex(
            nr + (255 - nr) * white,
            ng + (255 - ng) * white,
            nb + (255 - nb) * white,
        )

    return {
        "bg_page":    ds(0.07, 0.94),
        "bg_surface": ds(0.10, 0.89),
        "bg_muted":   ds(0.14, 0.79),
        "border":     ds(0.18, 0.73),
    }


# ── Full palette builder ──────────────────────────────────────────────────────

def _build_palette(raw):
    p = _scale(raw["primary"])
    s = _scale(raw["secondary"])
    a = _scale(raw["accent"])
    surf = _surfaces(raw["primary"])

    return {
        # Primary
        "primary":       p["base"],
        "primary_dark":  p["dark"],
        "primary_light": p["light"],
        "primary_pale":  p["pale"],
        "primary_faint": p["faint"],
        "on_primary":    _on_color(raw["primary"]),
        # Secondary
        "secondary":       s["base"],
        "secondary_dark":  s["dark"],
        "secondary_light": s["light"],
        "secondary_pale":  s["pale"],
        "secondary_faint": s["faint"],
        "on_secondary":    _on_color(raw["secondary"]),
        # Accent
        "accent":       a["base"],
        "accent_dark":  a["dark"],
        "accent_light": a["light"],
        "accent_pale":  a["pale"],
        "accent_faint": a["faint"],
        "on_accent":    _on_color(raw["accent"]),
        # Surfaces
        "bg_page":    surf["bg_page"],
        "bg_surface": surf["bg_surface"],
        "bg_muted":   surf["bg_muted"],
        "border":     surf["border"],
        # Text
        "text_heading": _darken(raw["primary"], 0.62),
        "text_body":    "#374151",
        "text_muted":   "#6B7280",
        "text_faint":   "#9CA3AF",
        # Status — submitted uses secondary (informational)
        "status_submitted_bg":     s["faint"],
        "status_submitted_text":   s["dark"],
        "status_submitted_border": s["pale"],
        # Status — under_review stays semantic amber
        "status_review_bg":        "#FEFCE8",
        "status_review_text":      "#A16207",
        "status_review_border":    "#FDE68A",
        # Status — matched uses accent (attention)
        "status_matched_bg":       a["faint"],
        "status_matched_text":     a["dark"],
        "status_matched_border":   a["pale"],
        # Status — resolved uses primary (success = brand)
        "status_resolved_bg":      p["faint"],
        "status_resolved_text":    p["dark"],
        "status_resolved_border":  p["pale"],
        # Status — closed is always neutral grey
        "status_closed_bg":        "#F3F4F6",
        "status_closed_text":      "#6B7280",
        "status_closed_border":    "#E5E7EB",
    }


# ── CSS generator ─────────────────────────────────────────────────────────────

def _build_css(c):
    pairs = [
        ("--color-primary",        c["primary"]),
        ("--color-primary-dark",   c["primary_dark"]),
        ("--color-primary-light",  c["primary_light"]),
        ("--color-primary-pale",   c["primary_pale"]),
        ("--color-primary-faint",  c["primary_faint"]),
        ("--on-primary",           c["on_primary"]),
        ("--color-secondary",       c["secondary"]),
        ("--color-secondary-dark",  c["secondary_dark"]),
        ("--color-secondary-light", c["secondary_light"]),
        ("--color-secondary-pale",  c["secondary_pale"]),
        ("--color-secondary-faint", c["secondary_faint"]),
        ("--on-secondary",          c["on_secondary"]),
        ("--color-accent",       c["accent"]),
        ("--color-accent-dark",  c["accent_dark"]),
        ("--color-accent-light", c["accent_light"]),
        ("--color-accent-pale",  c["accent_pale"]),
        ("--color-accent-faint", c["accent_faint"]),
        ("--on-accent",          c["on_accent"]),
        ("--color-bg-page",    c["bg_page"]),
        ("--color-bg-surface", c["bg_surface"]),
        ("--color-bg-muted",   c["bg_muted"]),
        ("--color-border",     c["border"]),
        ("--color-text-heading", c["text_heading"]),
        ("--color-text-body",    c["text_body"]),
        ("--color-text-muted",   c["text_muted"]),
        ("--color-text-faint",   c["text_faint"]),
        ("--status-submitted-bg",     c["status_submitted_bg"]),
        ("--status-submitted-text",   c["status_submitted_text"]),
        ("--status-submitted-border", c["status_submitted_border"]),
        ("--status-review-bg",        c["status_review_bg"]),
        ("--status-review-text",      c["status_review_text"]),
        ("--status-review-border",    c["status_review_border"]),
        ("--status-matched-bg",       c["status_matched_bg"]),
        ("--status-matched-text",     c["status_matched_text"]),
        ("--status-matched-border",   c["status_matched_border"]),
        ("--status-resolved-bg",      c["status_resolved_bg"]),
        ("--status-resolved-text",    c["status_resolved_text"]),
        ("--status-resolved-border",  c["status_resolved_border"]),
        ("--status-closed-bg",        c["status_closed_bg"]),
        ("--status-closed-text",      c["status_closed_text"]),
        ("--status-closed-border",    c["status_closed_border"]),
        ("--font-display",         "'Playfair Display', Georgia, 'Times New Roman', serif"),
        ("--font-body",            "'Inter', 'Segoe UI', system-ui, sans-serif"),
        ("--font-display-spacing", "0em"),
    ]

    lines = [":root {"]
    for prop, val in pairs:
        lines.append("  " + prop + ": " + val + ";")
    lines.append("}")

    lines += [
        "",
        "/* Base */",
        "body { font-family: var(--font-body); color: var(--color-text-body); background: var(--color-bg-page); }",
        "h1, h2, h3, .font-display { font-family: var(--font-display); letter-spacing: var(--font-display-spacing); color: var(--color-text-heading); }",
        "",
        "/* Buttons */",
        ".btn-primary { display:inline-block; background:var(--color-primary); color:var(--on-primary); padding:.6rem 1.4rem; border-radius:.5rem; font-weight:700; font-size:.875rem; border:none; cursor:pointer; text-decoration:none; transition:background .15s; }",
        ".btn-primary:hover { background:var(--color-primary-dark); }",
        ".btn-secondary { display:inline-block; background:var(--color-secondary); color:var(--on-secondary); padding:.6rem 1.4rem; border-radius:.5rem; font-weight:700; font-size:.875rem; border:none; cursor:pointer; text-decoration:none; transition:background .15s; }",
        ".btn-secondary:hover { background:var(--color-secondary-dark); }",
        ".btn-accent { display:inline-block; background:var(--color-accent); color:var(--on-accent); padding:.6rem 1.4rem; border-radius:.5rem; font-weight:700; font-size:.875rem; border:none; cursor:pointer; text-decoration:none; transition:background .15s; }",
        ".btn-accent:hover { background:var(--color-accent-dark); }",
        ".btn-outline { display:inline-block; background:transparent; color:var(--color-primary); border:1.5px solid var(--color-primary); padding:.6rem 1.4rem; border-radius:.5rem; font-weight:700; font-size:.875rem; cursor:pointer; text-decoration:none; transition:background .15s; }",
        ".btn-outline:hover { background:var(--color-primary-faint); }",
        "",
        "/* Cards */",
        ".card { background:var(--color-bg-surface); border:1px solid var(--color-border); border-radius:1rem; box-shadow:0 1px 3px rgba(0,0,0,.06); }",
        "",
        "/* Nav */",
        ".nav-link { color:var(--color-text-muted); font-weight:500; font-size:.875rem; text-decoration:none; transition:color .15s; }",
        ".nav-link:hover { color:var(--color-primary); }",
        ".nav-link-active { color:var(--color-primary); font-weight:700; }",
        "",
        "/* Status badges */",
        ".status-submitted    { background:var(--status-submitted-bg);  color:var(--status-submitted-text);  border:1px solid var(--status-submitted-border);  border-radius:9999px; padding:.15rem .75rem; font-size:.75rem; font-weight:600; display:inline-block; }",
        ".status-under_review { background:var(--status-review-bg);     color:var(--status-review-text);     border:1px solid var(--status-review-border);     border-radius:9999px; padding:.15rem .75rem; font-size:.75rem; font-weight:600; display:inline-block; }",
        ".status-matched      { background:var(--status-matched-bg);    color:var(--status-matched-text);    border:1px solid var(--status-matched-border);    border-radius:9999px; padding:.15rem .75rem; font-size:.75rem; font-weight:600; display:inline-block; }",
        ".status-resolved     { background:var(--status-resolved-bg);   color:var(--status-resolved-text);   border:1px solid var(--status-resolved-border);   border-radius:9999px; padding:.15rem .75rem; font-size:.75rem; font-weight:600; display:inline-block; }",
        ".status-closed       { background:var(--status-closed-bg);     color:var(--status-closed-text);     border:1px solid var(--status-closed-border);     border-radius:9999px; padding:.15rem .75rem; font-size:.75rem; font-weight:600; display:inline-block; }",
        "",
        "/* Focus ring uses accent */",
        "*:focus-visible { outline:2px solid var(--color-accent); outline-offset:3px; border-radius:4px; }",
    ]

    return "\n".join(lines)


# ── Public API ────────────────────────────────────────────────────────────────

_theme_cache = {}


def load_theme():
    global _theme_cache
    if not _theme_cache or os.environ.get("FLASK_ENV") != "production":
        raw = _parse_dot_colors()
        palette = _build_palette(raw)
        _theme_cache = {
        "primary":   raw["primary"],
        "secondary": raw["secondary"],
        "accent":    raw["accent"],
        "colors":    palette,
        "fonts": {
            "display": {
                "google_import": "https://fonts.googleapis.com/css2?family=Playfair+Display:ital,wght@0,400;0,600;0,700;0,800;1,400;1,700&display=swap",
                "name": "Playfair Display",
                "css_stack": "'Playfair Display', Georgia, 'Times New Roman', serif",
                "letter_spacing": "0em"
            },
            "body": {
                "google_import": "https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap",
                "name": "Inter",
                "css_stack": "'Inter', 'Segoe UI', system-ui, sans-serif"
            }
        },
        "site": {
            "name": "ReFind",
            "tagline": "Lost and Found Portal",
            "copyright": "2026 ReFind — Helping communities reconnect."
                },
        "translation": {
                "enabled": True,
                "default_lang": "en",
                "widget_position": "top-right",
                "supported_langs": ["en", "hi", "te", "ta", "kn", "ml", "bn", "fr", "de", "es", "ar", "zh", "ja", "ko", "ru", "pt"]
            }
            }
    return _theme_cache


def build_css_vars(theme):
    return _build_css(theme["colors"])


def init_theme(app):
    """Call once in app.py. Injects `theme` and `css_vars` into every template."""

    @app.context_processor
    def _inject():
        t = load_theme()
        return {"theme": t, "css_vars": build_css_vars(t)}

    from flask import jsonify as _j, session as _s

    @app.route("/admin/reload-theme", methods=["POST"])
    def _reload():
        if not _s.get("admin"):
            return _j({"ok": False, "error": "Unauthorized"}), 401
        global _theme_cache
        _theme_cache = {}
        return _j({"ok": True, "message": "Theme reloaded from .colors"})
