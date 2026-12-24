"""Routes: pages and settings

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from flask import jsonify
from flask import redirect
from flask import render_template
from flask import request
from flask import send_from_directory
from pathlib import Path
import os
from web.engine._host import H

# ── moved code ──
# ─── Routes ──────────────────────────────────────────────────────────────────

@H.app.route("/")
def index():
    return redirect("/pp/")          # land on the PulsarPrime app; /setup is the legacy settings page, kept but no longer the entry

@H.app.route("/setup")
def setup():
    cfg = H.load_cfg()
    return render_template("settings.html", cfg=cfg)

@H.app.route("/loading")
def loading():
    cfg = H.load_cfg()
    pri, sec = H.get_model_info(cfg)
    return render_template("loading.html", pri=pri, sec=sec)

UI_THEMES = ("dark", "light", "cream")

def ui_theme(cfg: dict) -> str:
    t = (cfg.get("ui_theme") or "dark").strip()
    return t if t in UI_THEMES else "dark"

@H.app.route("/game")
def game():
    cfg = H.load_cfg()
    pri, sec = H.get_model_info(cfg)
    db  = H.get_db(cfg)
    stats = H.get_stats(db)
    nmode = cfg.get("narration_mode", "continue")
    if nmode not in H.NARRATION_MODES:
        nmode = "continue"
    return render_template("game.html", pri=pri, sec=sec, stats=stats, theme=ui_theme(cfg), narration_mode=nmode)

# ─── PulsarPrime front-end (same-origin static mount) ─────────────────────────
# PulsarPrime is the polished front-end. We serve its static files from this Flask
# app so it lives on the SAME origin — /api/* calls need no CORS, and it reuses the
# campaign/keys/settings/build/play endpoints directly.
# The UI lives in this same project under ui/app/ (BASE is the project root);
# override with PULSAR_APP_DIR.
PP_APP = Path(os.environ.get("PULSAR_APP_DIR", str(H.BASE / "ui" / "app")))

@H.app.route("/pp/")
@H.app.route("/pp/<path:relpath>")
def pulsar(relpath="index.html"):
    """Serve the PulsarPrime front-end under /pp/ (index.html by default).
    Relative links inside the pages resolve against /pp/ so page↔page and
    assets/… hrefs work unchanged."""
    if not relpath or relpath.endswith("/"):
        relpath = (relpath or "") + "index.html"
    target = (PP_APP / relpath)
    if target.is_dir():                       # /pp/assets → /pp/assets/index.html (unused, but safe)
        relpath = relpath.rstrip("/") + "/index.html"
    if not PP_APP.exists():
        return jsonify({"error": f"PulsarPrime app dir not found: {PP_APP}"}), 404
    return send_from_directory(str(PP_APP), relpath)

@H.app.route("/api/ui-theme", methods=["POST"])
def api_ui_theme():
    """Persist the player's UI theme choice (dark/light/cream) so it survives across sessions/browsers."""
    t = (request.get_json(force=True) or {}).get("theme", "dark")
    if t not in UI_THEMES:
        t = "dark"
    cfg = H.load_cfg(); cfg["ui_theme"] = t; H.save_cfg(cfg)
    return jsonify({"ok": True, "theme": t})

@H.app.route("/api/narration-mode", methods=["POST"])
def api_narration_mode():
    """Persist the composer narration-mode toggle (continue/reframe) so it governs the next turn and survives sessions."""
    m = (request.get_json(force=True) or {}).get("mode", "continue")
    if m not in H.NARRATION_MODES:
        m = "continue"
    cfg = H.load_cfg(); cfg["narration_mode"] = m; H.save_cfg(cfg)
    return jsonify({"ok": True, "mode": m})

# ─── API ─────────────────────────────────────────────────────────────────────

@H.app.route("/api/detect", methods=["POST"])
def api_detect():
    url = request.get_json(force=True).get("url","")
    return jsonify(H.detect_provider(url))

@H.app.route("/api/version")
def api_version():
    """WINGAGENT §16 — the app's version name (one line in VERSION at the project root = the git
    tag this code was cut from), shown as small text on the settings page. Missing file → "".
    Rolling back = check out an older tag (its own VERSION comes with it)."""
    try:
        v = (H.BASE / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        v = ""
    return jsonify({"version": v})

@H.app.route("/api/settings")
def api_settings():
    """Last-used core config (raw, as saved) so the setup form can pre-fill the
    previous model/provider/key. Returns "" for unset fields — never the auto-detected
    default — so a blank model field still means "use provider default"."""
    cfg = H.load_cfg()
    def pack(c):
        return {"url": c.get("url",""), "model": c.get("model",""), "api_key": c.get("api_key","")}
    return jsonify({"primary":   pack(cfg.get("primary",   {})),
                    "secondary": pack(cfg.get("secondary", {}))})

@H.app.route("/api/save-settings", methods=["POST"])
def api_save_settings():
    d = request.get_json(force=True)
    # Start from what is on disk and overwrite ONLY the form's own fields. This used to build a
    # fresh dict and copy a hand-listed set of "advanced" keys back — so every key added later and
    # not added to that list was silently wiped the next time the Settings page was saved (it ate
    # the GameClock tuning keys and cache_prefix_order in real use). Preserve-by-default: a key the
    # form does not own survives, and a new engine lever needs no edit here.
    cfg = H.load_cfg()
    cfg["primary"]   = {"url": d.get("pri_url",""), "api_key": d.get("pri_key","")}
    cfg["secondary"] = {"url": d.get("sec_url",""), "api_key": d.get("sec_key","")}
    # A field the page did not send keeps its saved value (the current page sends only the two model slots).
    if "history_turns" in d: cfg["history_turns"] = int(d["history_turns"])
    auto = dict(cfg.get("auto_save") or {})
    if "as_enabled" in d: auto["enabled"]     = bool(d["as_enabled"])
    if "as_turns" in d:   auto["every_turns"] = int(d["as_turns"])
    if "as_keep" in d:    auto["keep_files"]  = int(d["as_keep"])
    cfg["auto_save"] = {"enabled": False, "every_turns": 5, "keep_files": 5, **auto}
    if d.get("pri_model"): cfg["primary"]["model"]   = d["pri_model"]
    if d.get("sec_model"): cfg["secondary"]["model"] = d["sec_model"]
    if "ingame_date" in d: cfg["ingame_date"] = bool(d["ingame_date"])
    H.save_cfg(cfg)
    return jsonify({"ok": True})
