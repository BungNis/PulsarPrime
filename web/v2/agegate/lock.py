#!/usr/bin/python3 -I
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

GATE = "web/v2/agegate"
SEAL = GATE + "/seal.json"
DOOR = "web/v2/agedoor.py"
TESTS = ("tests/v2/agegate_test.py", "tests/v2/agegate_down_test.py", "tests/v2/agegate_lock_test.py")
MUST = (GATE + "/__init__.py", GATE + "/lock.py", DOOR)
BLOCKS = {
    "minors_auditor": ("Prompts/v2/Auditor/core.txt", r"(?m)^\[MINORS\].*$"),
    "minors_narrator": ("Prompts/v2/Narrator/core.txt", r"(?m)^\[MINORS\].*$"),
    "adult_card": ("web/v2/intim.py", r"(?ms)^def adult_card\(.*?(?=^\S)"),
    "adult": ("web/v2/intim.py", r"(?ms)^def adult\(.*?(?=^\S)"),
}
HOOK = ".git/hooks/pre-commit"
HOOK_TEXT = """#!/bin/bash
# AGELOCK: no commit while the age gate does not match its seal or its test fails
cd "$(git rev-parse --show-toplevel)" || exit 1
PY=.venv/bin/python3; [ -x "$PY" ] || PY=python3
export PP_NO_BROWSER=1 PYTHONDONTWRITEBYTECODE=1
"$PY" web/v2/agegate/lock.py check || { echo "commit stopped: age gate seal"; exit 1; }
for t in agegate agegate_down; do "$PY" tests/v2/${t}_test.py >/dev/null 2>&1 || { echo "commit stopped: ${t}_test"; exit 1; }; done
"""
OPEN = ".agegate_open"
OPEN_MIN = 30
MARKS_IN = ".agegate_marks.json"
STATE = Path("/var/lib/pulsarprime-agelock")
HELPER = Path("/usr/local/sbin/pulsarprime-agelock")


def sha(b: bytes) -> str:
    return hashlib.sha256(b.replace(b"\r\n", b"\n")).hexdigest()


def files(root) -> list:
    g = Path(root) / GATE
    got = [str(p.relative_to(root)).replace(os.sep, "/") for p in sorted(g.rglob("*"))
           if p.is_file() and "__pycache__" not in p.parts and p.name != "seal.json"]
    return got + [f for f in (DOOR, *TESTS) if (Path(root) / f).is_file()]


def blocks(root) -> dict:
    out = {}
    for k, (f, pat) in BLOCKS.items():
        try:
            m = re.findall(pat, (Path(root) / f).read_text(encoding="utf-8"))
        except OSError:
            m = []
        out[k] = sha(m[0].rstrip().encode("utf-8")) if len(m) == 1 else None
    return out


def make_seal(root) -> dict:
    return {"files": {f: sha((Path(root) / f).read_bytes()) for f in files(root)}, "blocks": blocks(root)}


def problems(root) -> list:
    root = Path(root)
    try:
        s = json.loads((root / SEAL).read_text(encoding="utf-8"))
        want, wb = dict(s["files"]), dict(s["blocks"])
    except (OSError, ValueError, KeyError, TypeError):
        return ["seal missing or unreadable"]
    out, now = [], {f: sha((root / f).read_bytes()) for f in files(root)}
    out += [f"changed: {f}" for f in want if f in now and now[f] != want[f]]
    out += [f"not in the seal: {f}" for f in now if f not in want]
    out += [f"missing: {f}" for f in MUST if f not in now or f not in want]
    b = blocks(root)
    out += [f"changed block: {k}" for k in BLOCKS if b[k] is None or b[k] != wb.get(k)]
    return out


def mark_key(db, aid) -> str:
    return hashlib.sha256(f"{Path(db).name}|{aid}".encode("utf-8")).hexdigest()


def is_locked(root) -> bool:
    if os.name != "posix":
        return False
    fs = [Path(root) / f for f in (*files(root), SEAL)] + [Path(root) / GATE]
    return all(p.exists() and p.stat().st_uid == 0 and not p.stat().st_mode & 0o022 for p in fs)


def _log(state, **row):
    row = {"at": datetime.datetime.now().isoformat(timespec="seconds"), **row}
    with open(state / "log.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    os.chmod(state / "log.jsonl", 0o644)


def _targets(root):
    g = root / GATE
    out = [p for p in sorted(g.rglob("*"), reverse=True)] + [g, root / DOOR] + [root / t for t in TESTS if (root / t).exists()]
    return out + ([root / HOOK] if (root / HOOK).exists() else [])


def _flag(root, on, real):
    if not real:
        return True
    ps = [str(p) for p in _targets(root)]
    return subprocess.run(["/usr/bin/chattr", "+i" if on else "-i", "--", *ps], capture_output=True).returncode == 0


def _own(root, real):
    for p in _targets(root):
        if real:
            os.chown(p, 0, 0, follow_symlinks=False)
        os.chmod(p, 0o755 if p.is_dir() or p == root / HOOK else 0o644)


def _plain(root):
    if root != Path(os.path.realpath(root)) or not (root / MUST[0]).is_file():
        raise SystemExit("not a PulsarPrime folder")
    for p in [root / "web", root / "web/v2", root / "tests", root / "tests/v2", root / ".git", root / ".git/hooks", *_targets(root)]:
        if p.is_symlink():
            raise SystemExit(f"symlink refused: {p}")


def _save_copy(root, to):
    shutil.rmtree(to, ignore_errors=True)
    for f in (*files(root), SEAL):
        if (root / f).is_file():
            (to / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / f, to / f)


def _put(root, src):
    shutil.rmtree(root / GATE)
    for p in sorted(src.rglob("*")):
        if p.is_file():
            t = root / p.relative_to(src)
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, t)


def _seal(root):
    for c in (root / GATE).rglob("__pycache__"):
        shutil.rmtree(c, ignore_errors=True)
    (root / SEAL).write_text(json.dumps(make_seal(root), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _test(root, uid):
    py = root / ".venv/bin/python3"
    py = str(py) if py.exists() else sys.executable
    who = {}
    if os.geteuid() == 0 and uid:
        import pwd
        u = pwd.getpwuid(uid)
        who = {"user": uid, "group": u.pw_gid, "extra_groups": []}
    env = {"PATH": "/usr/bin:/bin", "PP_NO_BROWSER": "1", "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C.UTF-8"}
    for t in TESTS[:2]:
        if (root / t).is_file():
            r = subprocess.run([py, t], cwd=root, env=env, capture_output=True, text=True, timeout=120, **who)
            if r.returncode:
                return f"{Path(t).name}: {(r.stdout.strip().splitlines() or ['failed'])[-1][:300]}"
    return ""


def _tree_clean(d):
    out = []
    for p in sorted(d.rglob("*")):
        r = str(p.relative_to(d))
        if p.is_symlink():
            raise SystemExit(f"symlink refused: {r}")
        if p.is_file() and "__pycache__" not in p.parts:
            if not (r.startswith(GATE + "/") or r == DOOR or r in TESTS):
                raise SystemExit(f"not a file of the gate: {r}")
            if r != SEAL:
                out.append(r)
    return out


def _install(root, state, uid, real, why, who, act, new=None):
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    _flag(root, False, real)
    old = state / "kept" / ts
    _save_copy(root, old)
    before = make_seal(root)
    bad = ""
    try:
        if new is not None:
            _put(root, new)
        if (root / ".git/hooks").is_dir() and act == "setup":
            h = root / HOOK
            if h.exists() and "AGELOCK" not in h.read_text(encoding="utf-8", errors="replace"):
                raise SystemExit("another pre-commit hook is already there")
            h.write_text(HOOK_TEXT, encoding="utf-8")
        _seal(root)
        _own(root, real)
        bad = _test(root, uid) or "; ".join(problems(root))
    except (Exception, SystemExit) as e:
        bad = str(e) or repr(e)
    after = make_seal(root)
    changed = sorted({k for part in ("files", "blocks") for k in {**before[part], **after[part]} if before[part].get(k) != after[part].get(k)})
    if bad and act != "setup":
        _put(root, old)
        _own(root, real)
    if bad and act == "setup" and real:
        import pwd
        for p in _targets(root):
            os.chown(p, uid, pwd.getpwuid(uid).pw_gid, follow_symlinks=False)
    if not bad:
        _take_marks(root, state)
    hard = _flag(root, True, real) if not (bad and act == "setup") else False
    _log(state, act=act, who=who, why=why, changed=changed, result="refused: " + bad if bad else "ok", hard_lock=hard)
    return bad, changed


def _take_marks(root, state):
    f, keep = root / MARKS_IN, state / "marks.json"
    if not f.is_file() or f.is_symlink():
        return
    have = set(json.loads(keep.read_text(encoding="utf-8"))) if keep.exists() else set()
    new = {x for x in json.loads(f.read_text(encoding="utf-8")) if isinstance(x, str) and re.fullmatch(r"[0-9a-f]{64}", x)}
    keep.write_text(json.dumps(sorted(have | new)), encoding="utf-8")
    os.chmod(keep, 0o644)
    f.unlink()


def _expire(root, state):
    d = root / OPEN
    if d.is_dir() and not d.is_symlink():
        to = state / "expired" / datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(d, to, symlinks=True)
        shutil.rmtree(d)


def admin(act, root, why, who, uid, state=STATE, helper=HELPER, real=True):
    root = Path(root)
    _plain(root)
    state.mkdir(parents=True, exist_ok=True)
    os.chmod(state, 0o755)
    if act == "setup":
        bad, _ = _install(root, state, uid, real, why, who, act)
        if bad:
            print("NOT locked: " + bad)
            return 1
        shutil.copyfile(root / GATE / "lock.py", helper)
        os.chmod(helper, 0o755)
        print("locked")
        return 0
    if act == "open":
        _expire(root, state)
        d = root / OPEN
        _save_copy(root, d)
        if real:
            import pwd
            g = pwd.getpwuid(uid).pw_gid
            for p in [d, *d.rglob("*")]:
                os.chown(p, uid, g, follow_symlinks=False)
            subprocess.run(["systemd-run", f"--on-active={OPEN_MIN}m", str(helper), "admin-expire", str(root)], capture_output=True)
        _log(state, act=act, who=who, why=why, changed=[], result="ok")
        print(f"working copy: {d} ({OPEN_MIN} minutes)")
        return 0
    if act == "expire":
        if (root / OPEN).is_dir() and datetime.datetime.now().timestamp() - (root / OPEN).stat().st_ctime >= OPEN_MIN * 60 - 30:
            _expire(root, state)
            _log(state, act=act, who="timer", why="", changed=[], result="ok")
        return 0
    if act == "apply":
        d, new = root / OPEN, None
        if d.is_dir():
            if d.is_symlink():
                raise SystemExit("symlink refused")
            new = state / "incoming"
            shutil.rmtree(new, ignore_errors=True)
            shutil.copytree(d, new, symlinks=True)
            _tree_clean(new)
        bad, changed = _install(root, state, uid, real, why, who, act, new)
        if bad:
            print("refused, the old gate is back: " + bad)
            return 1
        shutil.copyfile(root / GATE / "lock.py", helper)
        shutil.rmtree(d, ignore_errors=True)
        print("applied and locked: " + (", ".join(changed) or "nothing changed"))
        return 0
    raise SystemExit("unknown act")


def pending(root) -> list:
    d = Path(root) / OPEN
    out = [p for p in problems(root)]
    if d.is_dir():
        a, b = make_seal(root)["files"], {f: sha((d / f).read_bytes()) for f in _tree_clean(d)}
        out += sorted(f"file: {k}" for k in {**a, **b} if a.get(k) != b.get(k))
    return out


def ask(act, why, who, root):
    from xml.sax.saxutils import escape as E
    if os.name != "posix" or not shutil.which("pkexec"):
        print("this machine has no pkexec window")
        return 2
    say = {"setup": "ล็อกส่วนความปลอดภัยด้านอายุ", "open": f"เปิดดูสำเนาของส่วนที่ล็อก {OPEN_MIN} นาที", "apply": "แก้ส่วนที่ล็อก"}[act]
    more = "\n".join(pending(root)[:12]) if act == "apply" else ""
    if act == "apply" and not more:
        print("nothing to apply")
        return 0
    if shutil.which("zenity"):
        t = f"<b>{E(who)} ขอ: {E(say)}</b>\n\nเหตุผล: {E(why)}" + (f"\n\nที่จะเปลี่ยน:\n{E(more)}" if more else "") + "\n\nกดอนุญาตแล้วเครื่องจะถามรหัสผู้ดูแล"
        if subprocess.run(["zenity", "--question", "--title=PulsarPrime · ความปลอดภัยด้านอายุ", "--width=520", "--timeout=280",
                           "--ok-label=อนุญาต", "--cancel-label=ไม่อนุญาต", "--text=" + t], stderr=subprocess.DEVNULL).returncode:
            print("not allowed")
            return 1
    run = ["/usr/bin/python3", "-I", str(root / GATE / "lock.py")] if act == "setup" else [str(HELPER)]
    return subprocess.run(["pkexec", *run, "admin-" + act, str(root), why, who]).returncode


def main(a):
    if a and a[0].startswith("admin-"):
        if os.geteuid() != 0:
            print("admin only")
            return 1
        return admin(a[0][6:], a[1], a[2] if len(a) > 2 else "", a[3] if len(a) > 3 else "", int(os.environ.get("PKEXEC_UID", "0")))
    root = Path(__file__).resolve().parents[3]
    if a[:1] == ["check"]:
        p = problems(root)
        print("\n".join(p) or "seal ok")
        return 1 if p else 0
    if a[:1] == ["status"]:
        print("locked" if is_locked(root) else "NOT locked", "·", "; ".join(problems(root)) or "seal ok")
        try:
            print("\n".join((STATE / "log.jsonl").read_text(encoding="utf-8").splitlines()[-5:]))
        except OSError:
            pass
        return 0
    if a[:1] == ["seal"]:
        _seal(root)
        print("sealed")
        return 0
    if len(a) == 4 and a[0] == "ask" and a[1] in ("setup", "open", "apply"):
        return ask(a[1], a[2], a[3], root)
    print("lock.py check | status | ask setup|open|apply \"why\" WHO")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
