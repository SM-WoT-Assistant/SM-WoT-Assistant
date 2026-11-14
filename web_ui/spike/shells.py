"""Shell spike runner — Stage 1 of the Web UI migration (docs/web-ui-migration.md).

Runs the SAME checklist against three candidate shells and writes a JSON verdict
per candidate (into %TEMP%\\sm_wot_spike, never into the repo).

  .venv-1\\Scripts\\python.exe web_ui\\spike\\shells.py a      pywebview 6.1 (frameless, on_top)
  .venv-1\\Scripts\\python.exe web_ui\\spike\\shells.py b      Edge --app= + Win32 HWND control
  .venv-1\\Scripts\\python.exe web_ui\\spike\\shells.py c      default browser (admin_web precedent)
  .venv-1\\Scripts\\python.exe web_ui\\spike\\shells.py report  merged checklist table

A and B open a REAL window: you inspect it, close it (A) or press Enter (B), then
the checklist is printed and saved. C opens a tab in your browser (structural FAIL
for frameless/topmost by design — a normal tab cannot own the desktop).

Checklist source: docs/web-ui-migration.md, Етап 1 (D1 decision gate).
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from ctypes import wintypes
from typing import cast

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from spike_server import DEFAULT_PORT, is_up  # noqa: E402

try:  # the Windows console defaults to cp1251 and dies on →/— glyphs
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

PORT = int(os.environ.get("SPIKE_PORT", str(DEFAULT_PORT)))
URL = f"http://127.0.0.1:{PORT}/"
OUT_DIR = os.path.join(tempfile.gettempdir(), "sm_wot_spike")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
AUTO = "auto" in [a.lower() for a in sys.argv[1:]]

WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_EX_TOPMOST = 0x00000008
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
SWP_NOZORDER = 0x0004
SWP_FRAMECHANGED, SWP_SHOWWINDOW, SWP_HIDEWINDOW = 0x0020, 0x0040, 0x0080

CHECKS = [
    ("frameless", "безрамковість (нема WS_CAPTION)"),
    ("topmost", "-topmost поверх інших вікон"),
    ("move", "переміщення вікна (SetWindowPos)"),
    ("resize", "зміна розміру вікна"),
    ("hide_show", "ховання/відновлення (F10 → трей)"),
    ("bg_win32", "Win32-виклики з фонового потоку (ризик acbb720)"),
    ("js_alive", "сторінка живе: JS виконується, ассети віддаються"),
    ("hotkeys", "гарячі клавіші сторінки (V/Del/Esc) — ручна перевірка"),
]

# --------------------------------------------------------------------------------------
# Win32 (argtypes are mandatory on x64 — AGENTS #1776: truncated HWND/args crash)
# --------------------------------------------------------------------------------------
u32 = ctypes.windll.user32
u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
u32.SetWindowPos.restype = wintypes.BOOL
u32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
u32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
u32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
u32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
u32.IsWindowVisible.argtypes = [wintypes.HWND]
u32.IsWindowVisible.restype = wintypes.BOOL
u32.IsWindow.argtypes = [wintypes.HWND]
u32.IsWindow.restype = wintypes.BOOL
u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
u32.GetWindowThreadProcessId.restype = wintypes.DWORD
u32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
u32.FindWindowW.restype = wintypes.HWND

_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
u32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
u32.EnumWindows.restype = wintypes.BOOL


def pid_of(hwnd: int) -> int:
    pid = wintypes.DWORD(0)
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def find_hwnds_by_pid(pid: int):
    """Top-level windows of a PID (root-owner only, largest first)."""
    out = []
    class RECT(ctypes.Structure):
        _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long),
                    ("r", ctypes.c_long), ("b", ctypes.c_long)]
    getrect = u32.GetWindowRect
    getrect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    getrect.restype = wintypes.BOOL
    gwof = u32.GetWindow
    gwof.argtypes = [wintypes.HWND, ctypes.c_uint]
    gwof.restype = wintypes.HWND

    found = []
    def cb(hwnd, _l):
        if pid_of(hwnd) == pid and u32.IsWindowVisible(hwnd):
            owner = gwof(hwnd, 4)  # GW_OWNER
            if not owner:
                found.append(hwnd)
        return True
    u32.EnumWindows(_WNDENUMPROC(cb), 0)
    for hwnd in found:
        rc = RECT()
        if getrect(hwnd, ctypes.byref(rc)):
            out.append((hwnd, (rc.r - rc.l) * (rc.b - rc.t)))
    out.sort(key=lambda x: -x[1])
    return [h for h, _a in out]


def find_hwnd_by_title(title: str) -> int:
    return int(u32.FindWindowW(None, title) or 0)


def has_caption(hwnd: int) -> bool:
    return bool(u32.GetWindowLongPtrW(hwnd, -16) & WS_CAPTION)  # GWL_STYLE


def is_topmost(hwnd: int) -> bool:
    return bool(u32.GetWindowLongPtrW(hwnd, -20) & WS_EX_TOPMOST)  # GWL_EXSTYLE


def set_topmost(hwnd: int, on: bool) -> bool:
    return bool(u32.SetWindowPos(hwnd, wintypes.HWND(-1 if on else -2),  # HWND_TOPMOST/NOTOPMOST
                                 0, 0, 0, 0,
                                 SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE))


def move_resize(hwnd, x, y, w, h, flags=0):
    return bool(u32.SetWindowPos(hwnd, None, x, y, w, h, flags or SWP_NOACTIVATE))


def show_window(hwnd, show: bool):
    return bool(u32.ShowWindow(hwnd, 5 if show else 0))  # SW_SHOW / SW_HIDE


def strip_caption(hwnd) -> bool:
    style = u32.GetWindowLongPtrW(hwnd, -16)
    u32.SetWindowLongPtrW(hwnd, -16, style & ~WS_CAPTION)
    return bool(u32.SetWindowPos(hwnd, None, 0, 0, 0, 0,
                                 SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED))


# --------------------------------------------------------------------------------------
# shared helpers
# --------------------------------------------------------------------------------------
_server_proc: subprocess.Popen | None = None


def ensure_server() -> tuple[bool, str]:
    """Returns (already_running, note). Starts spike_server.py if nothing listens."""
    global _server_proc
    if is_up(PORT):
        return True, f"port {PORT} already in use (assumed ours)"
    _server_proc = subprocess.Popen(
        [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "spike_server.py"), str(PORT)],
        cwd=os.path.dirname(os.path.abspath(__file__)),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(40):
        if is_up(PORT):
            return False, f"started own server on {PORT}"
        time.sleep(0.1)
    raise RuntimeError("spike server did not start")


def stop_server(started: bool):
    global _server_proc
    if started and _server_proc and _server_proc.poll() is None:
        _server_proc.terminate()
        try:
            _server_proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            _server_proc.kill()
    _server_proc = None


def background_win32_stress(hwnd: int, seconds: float = 1.5) -> str:
    """Call SetWindowPos from a BACKGROUND thread — the acbb720 failure mode.
    PASS = the process survived and the window still exists."""
    outcome = {"v": "FAIL"}
    def worker():
        try:
            for _ in range(int(seconds * 20)):
                u32.SetWindowPos(hwnd, None, 0, 0, 0, 0,
                                 SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
                time.sleep(0.05)
            outcome["v"] = "PASS" if u32.IsWindow(hwnd) else "FAIL(window gone)"
        except Exception as exc:  # noqa: BLE001
            outcome["v"] = f"FAIL({type(exc).__name__})"
    t = threading.Thread(target=worker, daemon=True)
    t.start(); t.join(seconds + 1.0)
    return outcome["v"] if not t.is_alive() else "FAIL(thread stuck)"


def save_result(tag: str, data: dict):
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, f"spike_result_{tag}.json")
    with open(path, "w", encoding="utf-8") as fp:
        json.dump(data, fp, indent=2, ensure_ascii=False)
    return path


def ask(title: str) -> str:
    try:
        return input(title + "\n> ").strip()
    except EOFError:
        return ""


_DONE: dict[str, bool] = {}


def finish(tag: str, title: str, candidate: str, checks: dict, notes: dict):
    """Print + save the checklist exactly once (probe thread and main thread both may call)."""
    if _DONE.get(tag):
        return
    _DONE[tag] = True
    path = save_result(tag, {"candidate": candidate, "checks": checks,
                             "notes": notes, "url": URL,
                             "mode": "auto" if AUTO else "interactive"})
    print_checklist(title, checks, notes)
    print(f"saved -> {path}")


# --------------------------------------------------------------------------------------
# candidate A — pywebview 6.1 (frameless + on_top, official PyInstaller hook)
# --------------------------------------------------------------------------------------
def run_a():
    try:
        import webview  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        print(f"[A] pywebview unavailable: {exc}")
        return
    started_note = ensure_server()[1]
    print(f"[A] {started_note}")
    checks: dict[str, str] = {k: "manual" if k == "hotkeys" else "FAIL" for k, _ in CHECKS}
    notes: dict[str, str] = {}
    TITLE = "SM WoT Assistant — spike A (pywebview)"

    win = webview.create_window(TITLE, URL, width=1120, height=780, x=100, y=80,
                                frameless=True, resizable=True, on_top=True,
                                easy_drag=False)  # easy_drag False -> we test our own drag
    win = cast("webview.Window", win)
    assert win is not None

    loaded = {"v": False}
    win.events.loaded += lambda: loaded.__setitem__("v", True)

    def probe():
        hwnd = 0
        for _ in range(60):                       # wait for the window to appear
            time.sleep(0.1)
            hwnd = find_hwnd_by_title(TITLE)
            if hwnd:
                break
        if not hwnd:
            notes["frameless"] = "window HWND not found"
            if AUTO:
                checks["js_alive"] = "FAIL(no HWND)"
                finish("a", "A — pywebview", "pywebview 6.1 + WebView2", checks, notes)
                try:
                    win.destroy()
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.5)
                os._exit(2)
            return
        time.sleep(1.0)                            # past WebView2 async init
        checks["frameless"] = "PASS" if not has_caption(hwnd) else "FAIL(caption present)"
        notes["frameless"] = "pywebview frameless=True" + ("" if not has_caption(hwnd) else " — caption still there")

        checks["topmost"] = "PASS" if (set_topmost(hwnd, True) and is_topmost(hwnd)) else "FAIL"
        checks["move"] = "PASS" if move_resize(hwnd, 140, 90, 1120, 780, 0) else "FAIL"
        time.sleep(0.3)
        checks["resize"] = "PASS" if move_resize(hwnd, 0, 0, 1160, 800, SWP_NOMOVE) else "FAIL"
        checks["hide_show"] = "PASS" if (show_window(hwnd, False) and not u32.IsWindowVisible(hwnd)) else "FAIL"
        time.sleep(0.25)
        show_window(hwnd, True)
        if checks["hide_show"] == "PASS" and not u32.IsWindowVisible(hwnd):
            checks["hide_show"] = "FAIL(restore)"

        checks["bg_win32"] = background_win32_stress(hwnd)   # <-- acbb720 probe

        try:
            r = win.evaluate_js("!!document.getElementById('cv') && document.querySelectorAll('#topbar .tb').length")
            checks["js_alive"] = "PASS" if r and r not in (0, "0", None) else f"FAIL({r!r})"
        except Exception as exc:  # noqa: BLE001
            checks["js_alive"] = f"FAIL({type(exc).__name__})"

        if AUTO:
            checks["hotkeys"] = "manual (auto mode — проганявся без користувача)"
            try:
                finish("a", "A — pywebview", "pywebview 6.1 + WebView2", checks, notes)
            finally:
                time.sleep(0.3)
                try:
                    win.destroy()
                except Exception as exc:  # noqa: BLE001
                    print(f"[A] destroy failed: {type(exc).__name__}: {exc}")

    threading.Thread(target=probe, daemon=True).start()
    if AUTO:
        def _watchdog():                       # never leave a stray window / hung main loop
            time.sleep(30)
            finish("a", "A — pywebview", "pywebview 6.1 + WebView2", checks, notes)
            print("[A] watchdog exit (window did not close)")
            os._exit(4)
        threading.Thread(target=_watchdog, daemon=True).start()
    try:
        webview.start()                            # blocks until the window closes
    except Exception as exc:  # noqa: BLE001
        print(f"[A] crashed: {type(exc).__name__}: {exc}")
        checks["js_alive"] = f"FAIL(crash {type(exc).__name__})"

    if AUTO:
        stop_server(True)
        finish("a", "A — pywebview", "pywebview 6.1 + WebView2", checks, notes)
        return

    checks["hotkeys"] = ask("[A] ручна перевірка: у вікні натисни V / Del / Esc і подивись статус-бар. ok? (y/n)")
    checks["hotkeys"] = "PASS" if checks["hotkeys"].lower().startswith("y") else "FAIL"
    stop_server(True)
    finish("a", "A — pywebview", "pywebview 6.1 + WebView2", checks, notes)


# --------------------------------------------------------------------------------------
# candidate B — Edge --app= (chromium application window) + our Win32 control
# --------------------------------------------------------------------------------------
def run_b(strip=False):
    tag = "b_strip" if strip else "b"
    started_note = ensure_server()[1]
    print(f"[B] {started_note}")
    checks: dict[str, str] = {k: "manual" if k == "hotkeys" else "FAIL" for k, _ in CHECKS}
    notes: dict[str, str] = {"edge": EDGE if os.path.exists(EDGE) else "EDGE NOT FOUND"}
    if not os.path.exists(EDGE):
        print_checklist("B — Edge --app", checks, notes)
        return

    profile = os.path.join(tempfile.gettempdir(), "sm_wot_spike_profile_b")
    cmd = [EDGE, f"--app={URL}", f"--user-data-dir={profile}", "--no-first-run",
           "--no-default-browser-check", "--disable-extensions",
           "--window-size=1120,780", "--window-position=100,80"]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"[B] started Edge pid={proc.pid}; waiting for window…")

    if AUTO:
        def _watchdog():
            time.sleep(40)
            finish(tag, "B — Edge --app", "Edge --app + Win32", checks, notes)
            print("[B] watchdog exit")
            os._exit(5)
        threading.Thread(target=_watchdog, daemon=True).start()

    hwnd = 0
    for _ in range(100):
        time.sleep(0.1)
        found = find_hwnds_by_pid(proc.pid)
        if found:
            hwnd = found[0]
            break
    if not hwnd:
        print("[B] no top-level window found for our Edge instance")
        checks["js_alive"] = "FAIL(no window)"
        stop_server(True)
        finish(tag, "B — Edge --app", "Edge --app + Win32", checks, notes)
        return

    time.sleep(1.0)
    notes["hwnd"] = hex(hwnd)
    checks["frameless"] = "PASS" if not has_caption(hwnd) else "FAIL(caption present)"
    if strip and checks["frameless"].startswith("FAIL"):
        if strip_caption(hwnd):
            time.sleep(0.4)
            checks["frameless"] = "PASS" if not has_caption(hwnd) else "FAIL(strip failed)"
            notes["frameless"] = "WS_CAPTION stripped by us (test mode)"
    else:
        notes["frameless"] = "Chromium --app keeps a title bar; strip_caption=True tests removal"

    checks["topmost"] = "PASS" if (set_topmost(hwnd, True) and is_topmost(hwnd)) else "FAIL"
    checks["move"] = "PASS" if move_resize(hwnd, 130, 95, 1120, 780, 0) else "FAIL"
    time.sleep(0.3)
    checks["resize"] = "PASS" if move_resize(hwnd, 0, 0, 1180, 810, SWP_NOMOVE) else "FAIL"
    checks["hide_show"] = "PASS" if (show_window(hwnd, False) and not u32.IsWindowVisible(hwnd)) else "FAIL"
    time.sleep(0.25)
    show_window(hwnd, True)
    if checks["hide_show"] == "PASS" and not u32.IsWindowVisible(hwnd):
        checks["hide_show"] = "FAIL(restore)"

    checks["bg_win32"] = background_win32_stress(hwnd)
    checks["js_alive"] = "manual (поглянь у вікно: топбар + права палітра мають бути видимі)"

    if AUTO:
        checks["hotkeys"] = "manual (auto mode — проганявся без користувача)"
    else:
        ask("[B] перевір у вікні: топбар/палітра, кнопки, FPS-тест (ALL), V/Del/Esc у статус-барі. "
            "Натисни Enter щоб закрити")
        checks["hotkeys"] = "PASS" if ask("[B] V/Del/Esc працюють? (y/n)").lower().startswith("y") else "FAIL"

    # close only OUR profile tree (never the user's other Edge windows)
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.4)
    checks["hide_show"] = (checks["hide_show"] + "+closed") if checks["hide_show"].startswith("PASS") \
        else checks["hide_show"]
    stop_server(True)
    finish(tag, "B — Edge --app", "Edge --app + Win32 HWND", checks, notes)


# --------------------------------------------------------------------------------------
# candidate C — default browser tab (admin_web precedent)
# --------------------------------------------------------------------------------------
def run_c():
    import webbrowser
    started_note = ensure_server()[1]
    print(f"[C] {started_note}")
    checks = {
        "frameless": "FAIL(структурно: вкладка/вікно браузера)",
        "topmost": "FAIL(структурно: керувати вікном користувацького браузера неприпустимо)",
        "move": "FAIL(структурно)",
        "resize": "FAIL(структурно)",
        "hide_show": "FAIL(структурно)",
        "bg_win32": "N/A (нема свого HWND)",
        "js_alive": "manual (сторінка відкрилась?)",
        "hotkeys": "manual",
    }
    notes = {"note": "той самий шлях, що admin_web/ (Flask + звичайний браузер); "
                     "керування рамкою/позицією/топ-мостом недоступне"}
    webbrowser.open(URL)
    if AUTO:
        checks["js_alive"] = "manual (auto mode)"
        checks["hotkeys"] = "manual (auto mode)"
    else:
        print("[C] відкрив у браузері. Перевір FPS-тест, тоді:")
        checks["js_alive"] = "PASS" if ask("[C] сторінка з топбаром і палітрою відкрилась? (y/n)").lower().startswith("y") else "FAIL"
        checks["hotkeys"] = "PASS" if ask("[C] V/Del/Esc міняють статус-бар? (y/n)").lower().startswith("y") else "FAIL"
    stop_server(True)
    finish("c", "C — браузер", "default browser", checks, notes)


# --------------------------------------------------------------------------------------
def print_checklist(title, checks, notes=None):
    print("\n" + "=" * 72)
    print(title)
    print("=" * 72)
    for key, label in CHECKS:
        print(f"  {label:<46} {checks.get(key, 'FAIL')}")
    if notes:
        for k, v in notes.items():
            print(f"    · {k}: {v}")
    print()


def report():
    rows: dict[str, dict] = {}
    for tag in ("a", "b", "b_strip", "c"):
        p = os.path.join(OUT_DIR, f"spike_result_{tag}.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fp:
                rows[tag] = json.load(fp)
    if not rows:
        print(f"нема результатів у {OUT_DIR} — запусти shells.py a/b/c")
        return
    labels = {"a": "A", "b": "B", "b_strip": "B+strip", "c": "C"}
    print("\nLEGENDA:")
    for t in sorted(rows):
        print(f"  {labels[t]:<8} {rows[t]['candidate']}  [{rows[t].get('mode', '?')}]")
    print("\nCHECKLIST:")
    hdr = f"{'перевірка':<46}" + "".join(f"{labels[t]:>18}" for t in sorted(rows))
    print(hdr)
    print("-" * (46 + 18 * len(rows)))
    for key, label in CHECKS:
        line = f"{label:<46}"
        for t in sorted(rows):
            v = str(rows[t]["checks"].get(key, "-"))
            line += f"{v[:17]:>18}"
        print(line)
    print("-" * (46 + 18 * len(rows)))
    for t in sorted(rows):
        print(f"{labels[t]:<8} verdict: " +
              ("SHELL FITS (ручні пункти лишились)" if all(
                  not str(v).startswith("FAIL") and v != "N/A (нема свого HWND)"
                  for k, v in rows[t]["checks"].items() if k != "hotkeys")
               else "перевір уважно — див. пункти FAIL вище"))


if __name__ == "__main__":
    args = [a.lower() for a in sys.argv[1:]] or ["report"]
    for a in args:
        if a in ("auto", "strip"):      # modifiers, not candidates
            continue
        if a == "a":
            run_a()
        elif a == "b":
            run_b(strip="strip" in args)
        elif a == "c":
            run_c()
        elif a == "report":
            report()
        else:
            print(__doc__)
            break
