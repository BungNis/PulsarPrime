"""v2 · Wingman — a brand-new EMPTY v2 save (8A contract §7 POST /create · plan 8: the only way a real v2 save is born).

Meta.json engine:"v2" · narration_lang:"" (= never asked → red start gate; no narration_lang_set on purpose) · the top
rooms of a v2 save · Turn/index.json {seed} (plan 0.5.4: every roll derives from it). Nothing else: no PC, no opening,
no map — the Wingman fills those, and the start gate refuses ▶ until the red items exist.
Never selects the campaign (Settings.json db_path is not touched — ui_test_hazard / active_campaign_hazard).
"""
import secrets
from datetime import datetime

ROOMS = ("World", "World/places", "Actors", "Schedule", "Turn", "Index", "Events", "PP_Page", "_Durable")


class NewSaveError(ValueError):
    def __init__(self, code, msg=""):
        super().__init__(msg or code)
        self.code = code


def create(name: str, campaign_type: str = "oc", source: str = ""):
    """→ the new folder (Path). Raises NewSaveError(code): empty · bad-chars · reserved · trailing-dot · too-long ·
    bad-name · exists."""
    import web.app as A
    from web.v2.scene import write
    name = (name or "").strip()
    bad = A.campaign_name_reason(name)
    if bad:
        raise NewSaveError(bad)
    d = A._campaign_path(name)
    if d is None:
        raise NewSaveError("bad-name")
    if d.exists():
        raise NewSaveError("exists")
    ctype = campaign_type if campaign_type in ("oc", "fanfic") else "oc"
    d.mkdir(parents=True)
    for r in ROOMS:
        (d / r).mkdir(parents=True, exist_ok=True)
    write(d / "Meta.json", {"engine": "v2", "campaign_type": ctype, "source": (source or "").strip(),
                            "narration_lang": "", "mature": False,
                            "created": datetime.now().isoformat(timespec="seconds")})
    write(d / "Turn" / "index.json", {"seed": secrets.token_hex(8)})
    return d
