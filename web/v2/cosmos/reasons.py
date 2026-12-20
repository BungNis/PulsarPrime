"""reason code -> short Thai sentence (data: data/cosmos/reasons.json). Every generated value that needs an explanation
carries one of these codes."""
import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos"


@lru_cache(maxsize=1)
def codes() -> dict:
    return json.loads((DATA / "reasons.json").read_text(encoding="utf-8"))["codes"]


def th(code: str) -> str:
    c = codes().get(code)
    return c["th"] if c else ""


def missing(code_list) -> list:
    cs = codes()
    return [c for c in code_list if c not in cs or not cs[c].get("th")]
