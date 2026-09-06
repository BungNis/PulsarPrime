"""PulsarPrime — ดับเบิลคลิกไฟล์นี้เพื่อเล่น

Requires Python (Microsoft Store or python.org). Once Python is installed, Windows
associates .py with it, so a double-click launches the game directly — no .bat, no
.exe, nothing for Smart App Control to object to.

Everything the app needs is inside this folder: libraries live in vendor/, and the
engine reads and writes only under this directory. Nothing is installed on the PC.
"""
import os
import socket
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = 8091
MIN_PY = (3, 9)                      # Flask 3.1 / requests 2.34 floor
VERSION = "1.0.2"


def die(*lines):
    """Report a problem and hold the window open — a double-clicked script otherwise
    slams shut before anything can be read."""
    print()
    for ln in lines:
        print("  " + ln)
    print()
    try:
        input("  กด Enter เพื่อปิดหน้าต่างนี้ ...")
    except (EOFError, KeyboardInterrupt):
        pass
    sys.exit(1)


if sys.version_info < MIN_PY:
    die(f"[!] ต้องใช้ Python {'.'.join(map(str, MIN_PY))} ขึ้นไป",
        f"    เครื่องนี้เป็น {'.'.join(map(str, sys.version_info[:3]))}",
        "    ลง Python รุ่นใหม่กว่านี้ทับได้เลย แล้วดับเบิลคลิกไฟล์นี้อีกครั้ง")

if not (HERE / "vendor").is_dir():
    die("[!] หาโฟลเดอร์ vendor ไม่เจอ",
        "    แตกไฟล์ ZIP ไม่ครบ — ต้องมีโฟลเดอร์ vendor อยู่ข้าง ๆ ไฟล์นี้",
        "    ลองแตก ZIP ใหม่ทั้งอันลงโฟลเดอร์เปล่า")

# vendor/ มาก่อน เพื่อไม่ให้ไปหยิบไลบรารีคนละรุ่นที่ผู้ใช้อาจลงไว้เอง
sys.path.insert(0, str(HERE / "vendor"))
sys.path.insert(0, str(HERE))
os.chdir(HERE)                       # engine อ้าง path จากโฟลเดอร์นี้


def port_taken(port):
    """True when something already holds the port.

    This has to happen BEFORE app.run(): werkzeug catches the bind error itself and
    calls sys.exit(1), so what reaches us is SystemExit, never OSError — the old
    `except OSError` below could not fire, and the window slammed shut on a bare
    'Access denied'. Werkzeug also sets SO_REUSEADDR, which on Windows lets the
    second bind succeed and fails later at listen() with WSAEACCES instead of the
    WSAEADDRINUSE its own 'port is in use' message tests for. A plain bind with no
    SO_REUSEADDR asks the question straight and gets a straight answer.
    """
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


if __name__ == "__main__":
    if port_taken(PORT):
        die(f"[!] พอร์ต {PORT} ถูกใช้อยู่แล้ว",
            "    แปลว่าเปิดเกมค้างไว้อีกหน้าต่างหนึ่ง — สลับไปหน้าต่างนั้นได้เลย",
            f"    หรือเปิดที่  http://127.0.0.1:{PORT}/pp/  ในเบราว์เซอร์",
            "",
            "    ถ้าไม่ได้เปิดค้างไว้ ให้ปิดหน้าต่างสีดำทุกอันของเกมก่อน แล้วลองใหม่")

    try:
        from web.app import app
    except ModuleNotFoundError as e:
        die(f"[!] หาไลบรารีไม่เจอ: {e.name}",
            "    แตกไฟล์ ZIP ไม่ครบหรือเปล่า — ลองแตกใหม่ทั้งอันลงโฟลเดอร์เปล่า")

    print()
    print("  ╔══════════════════════════════════════════════╗")
    print("  ║              P u l s a r P r i m e           ║")
    print("  ╚══════════════════════════════════════════════╝")
    print()
    print(f"  รุ่น {VERSION}")
    print(f"  เปิดที่  http://127.0.0.1:{PORT}/pp/")
    print(f"  Python {'.'.join(map(str, sys.version_info[:3]))}")
    print()
    print("  ⚠ ห้ามปิดหน้าต่างนี้ระหว่างเล่น — ปิดเมื่อไหร่เกมดับเมื่อนั้น")
    print("     (เซฟไม่หาย) · เลิกเล่นค่อยปิด หรือกด Ctrl+C")
    print()

    if not os.environ.get("PP_NO_BROWSER"):
        import threading
        threading.Timer(1.5, open_browser).start()

    try:
        app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)
    except KeyboardInterrupt:
        print("\n  ปิดเกมแล้ว แล้วเจอกันใหม่ 👋\n")
    except SystemExit:
        # werkzeug's own bind handler. port_taken() above should have caught this
        # first; if something else raced us to the port, still say so plainly.
        die(f"[!] เปิดเซิร์ฟเวอร์ไม่ได้ — พอร์ต {PORT} น่าจะถูกใช้อยู่",
            "    ปิดหน้าต่างสีดำของเกมทุกอันก่อน แล้วดับเบิลคลิกไฟล์นี้ใหม่")
    except OSError as e:
        die(f"[!] เปิดเซิร์ฟเวอร์ไม่ได้: {e}",
            "    ปิดหน้าต่างสีดำของเกมทุกอันก่อน แล้วดับเบิลคลิกไฟล์นี้ใหม่")
