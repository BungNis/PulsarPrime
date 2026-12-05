"""PulsarPrime — ดับเบิลคลิกเพื่อเล่น · double-click to play

SHAREKIT ⑤ (12-05) · ONE launcher for every way the app ships (tools/pack_release.py copies it in as PulsarPrime.py):
  · PulsarPrime.py next to vendor/      Windows/Linux with Python installed — vendor/ holds every library (no pip, no net)
  · PulsarPrime.exe (PyInstaller)       Windows without Python — the libraries are frozen in; the app's own folders
                                        (web/ ui/ Prompts/ Config/ Database/) stay as plain files beside the .exe
  · the AppImage (AppRun → this file)   Linux — AppRun hands over PP_HOME, a writable copy outside the read-only image
The engine reads and writes only under its own folder. Nothing is installed on the computer.
PP_PORT / PP_NO_BROWSER: for tests (another port · no browser tab).
"""
import os
import socket
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
HERE = Path(os.environ.get("PP_HOME") or (Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent))
PORT = int(os.environ.get("PP_PORT") or 8091)
MIN_PY = (3, 9)
TH = not os.environ.get("PP_LANG", "").startswith("en")


def version():
    try:
        return (HERE / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "?"


def say(th, en):
    return th if TH else en


def die(*lines):
    """Report a problem and hold the window open — a double-clicked program otherwise closes before it can be read."""
    print()
    for ln in lines:
        print("  " + ln)
    print()
    try:
        if sys.stdin and sys.stdin.isatty():
            input(say("  กด Enter เพื่อปิดหน้าต่างนี้ ...", "  Press Enter to close this window ..."))
    except (EOFError, KeyboardInterrupt, OSError):
        pass
    sys.exit(1)


if sys.version_info < MIN_PY:
    die(say(f"[!] ต้องใช้ Python {'.'.join(map(str, MIN_PY))} ขึ้นไป (เครื่องนี้ {'.'.join(map(str, sys.version_info[:3]))})",
            f"[!] Python {'.'.join(map(str, MIN_PY))} or newer is needed (this is {'.'.join(map(str, sys.version_info[:3]))})"),
        say("    ลง Python รุ่นใหม่ แล้วดับเบิลคลิกไฟล์นี้อีกครั้ง", "    Install a newer Python, then double-click this file again"))

if not (HERE / "web" / "app.py").is_file():
    die(say("[!] หาโฟลเดอร์ web ไม่เจอ — แตกไฟล์ ZIP ไม่ครบ", "[!] The web folder is missing — the ZIP was not fully extracted"),
        say("    แตก ZIP ใหม่ทั้งอันลงโฟลเดอร์เปล่า", "    Extract the whole ZIP again into an empty folder"))

if (HERE / "vendor").is_dir():
    sys.path.insert(0, str(HERE / "vendor"))   # vendor/ first: never a different version the user installed
sys.path.insert(0, str(HERE))
os.chdir(HERE)
os.environ.setdefault("PYTHONUTF8", "1")
for s in (sys.stdout, sys.stderr):              # Thai through a Windows console (cp1252/cp874) must not crash a print
    try:
        s.reconfigure(errors="replace")
    except Exception:
        pass


def port_taken(port):
    """Asked BEFORE app.run(): werkzeug turns a bind error into SystemExit, and on Windows SO_REUSEADDR lets a second bind
    succeed and fail later — a plain bind with no SO_REUSEADDR gets a straight answer."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        return False
    except OSError:
        return True
    finally:
        s.close()


def open_browser():
    import webbrowser
    webbrowser.open(f"http://127.0.0.1:{PORT}/pp/")


def main():
    url = f"http://127.0.0.1:{PORT}/pp/"
    if port_taken(PORT):
        if not os.environ.get("PP_NO_BROWSER"):
            open_browser()                       # most likely the game is already open: just show it
        die(say(f"[!] พอร์ต {PORT} ถูกใช้อยู่ — น่าจะเปิดเกมค้างไว้แล้ว เปิดแท็บให้แล้ว", f"[!] Port {PORT} is in use — the game is probably open already; a tab was opened"),
            say(f"    หรือเปิด {url} ในเบราว์เซอร์", f"    Or open {url} in your browser"))
    try:
        from web.app import app
    except ModuleNotFoundError as e:
        die(say(f"[!] หาไลบรารีไม่เจอ: {e.name}", f"[!] A library is missing: {e.name}"),
            say("    แตก ZIP ใหม่ทั้งอันลงโฟลเดอร์เปล่า", "    Extract the whole ZIP again into an empty folder"))
    print()
    print("  ╔══════════════════════════════════════════════╗")
    print("  ║              P u l s a r P r i m e           ║")
    print("  ╚══════════════════════════════════════════════╝")
    print()
    print(say(f"  รุ่น {version()}  ·  เปิดที่  {url}", f"  version {version()}  ·  open  {url}"))
    print()
    print(say("  ⚠ ห้ามปิดหน้าต่างนี้ระหว่างเล่น — ปิดเมื่อไหร่เกมดับ (เซฟไม่หาย)", "  ⚠ Keep this window open while you play — closing it stops the game (saves are kept)"))
    print()
    if not os.environ.get("PP_NO_BROWSER"):
        import threading
        threading.Timer(1.5, open_browser).start()
    try:
        app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)
    except KeyboardInterrupt:
        print(say("\n  ปิดเกมแล้ว\n", "\n  Game closed\n"))
    except (SystemExit, OSError) as e:
        die(say(f"[!] เปิดเซิร์ฟเวอร์ไม่ได้ ({e})", f"[!] Could not start the server ({e})"),
            say("    ปิดหน้าต่างของเกมทุกอันก่อน แล้วเปิดใหม่", "    Close every game window first, then open it again"))


if __name__ == "__main__":
    main()
