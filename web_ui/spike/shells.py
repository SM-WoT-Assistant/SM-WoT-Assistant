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
u32 = ctypes.WinDLL("user32", use_last_error=True)   # use_last_error -> real GetLastError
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


def ask(title: str, timeout: float = 300.0) -> str:
    """Non-blocking question: stdin may be a closed/absent pipe when the runner is
    detached, and a plain input() would hang the whole checklist forever."""
    try:
        if not sys.stdin.isatty():
            print(f"  (не інтерактивна консоль — пункт пропущено: {title[:70]}…)")
            return ""
    except Exception:  # noqa: BLE001
        return ""
    box: list[str] = []

    def _read():
        try:
            box.append(input(title + "\n> ").strip())
        except (EOFError, OSError):
            box.append("")

    t = threading.Thread(target=_read, daemon=True)
    t.start()
    t.join(timeout)
    if not box:
        print("  (відповідь не надійшла за 300 с — пропускаю пункт)")
        return ""
    return box[0]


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
# --------------------------------------------------------------------------------------
# synthetic keyboard + in-shell FPS (verify mode: closes the gate without a human)
# --------------------------------------------------------------------------------------
def send_keys(vks: list[int]) -> tuple[bool, int]:
    """SendInput VK codes: 0x56=v, 0x2E=Delete, 0x1B=Escape (both keydown+keyup).

    The INPUT struct MUST carry MOUSEINPUT in the union: on x64 sizeof(INPUT) is 40
    bytes, not the 32 that a KEYBDINPUT-only union yields — SendInput then rejects
    cbSize and returns 0 (ERROR_INVALID_PARAMETER)."""
    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                    ("dwFlags", ctypes.c_uint), ("time", ctypes.c_uint),
                    ("dwExtraInfo", ctypes.c_size_t)]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                    ("mouseData", ctypes.c_uint), ("dwFlags", ctypes.c_uint),
                    ("time", ctypes.c_uint), ("dwExtraInfo", ctypes.c_size_t)]

    class INPUT_(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", ctypes.c_uint), ("u", INPUT_)]

    if ctypes.sizeof(INPUT) != 40:                      # x64 layout guard
        return False, -ctypes.sizeof(INPUT)

    # Extended keys need KEYEVENTF_EXTENDEDKEY: VK_DELETE shares scan 0x53 with
    # NumPad '.', so Chromium sees NumpadDecimal unless the extended bit is set.
    EXTENDED = {0x2E, 0x2D, 0x24, 0x21, 0x22, 0x23,     # Del Ins Home PgUp PgDn End
                0x25, 0x26, 0x27, 0x28}                 # arrows

    items: list[INPUT] = []
    for vk in vks:
        sc = u32.MapVirtualKeyW(vk, 0)                # explicit scancode, else code=''
        ext = 0x0001 if vk in EXTENDED else 0
        for flags in (ext, ext | 0x0002):             # down, then KEYEVENTF_KEYUP
            i = INPUT(type=1)                        # INPUT_KEYBOARD
            i.ki.wVk = vk
            i.ki.wScan = sc
            i.ki.dwFlags = flags
            items.append(i)
    arr = (INPUT * len(items))(*items)
    sent = u32.SendInput(len(items), ctypes.byref(arr), ctypes.sizeof(INPUT))
    return sent == len(items), sent


def probe_keys(win, hwnd: int) -> tuple[str, str]:
    """Focus the shell, send V/Del/Esc, read the page's keylog back."""
    try:
        win.evaluate_js("window.__KEYLOG=[]")
    except Exception as exc:  # noqa: BLE001
        return f"FAIL(js {type(exc).__name__})", ""

    u32.SetForegroundWindow(hwnd)
    time.sleep(0.4)
    if u32.GetForegroundWindow() != hwnd:
        # Windows foreground-lock fallback: the ALT trick unlocks SetForegroundWindow
        u32.keybd_event(0x12, 0, 0, 0)               # ALT down
        time.sleep(0.1)
        u32.SetForegroundWindow(hwnd)
        u32.keybd_event(0x12, 0, 0x0002, 0)          # ALT up
        time.sleep(0.4)
    if u32.GetForegroundWindow() != hwnd:
        return "FAIL(focus)", "вікно не стало foreground — синтетичні клавіші пішли б не туди"

    ok, sent = send_keys([0x56, 0x2E, 0x1B])         # v, Delete, Escape
    last_err = ctypes.get_last_error()
    time.sleep(0.6)
    log = ""
    try:
        log = win.evaluate_js("window.__KEYLOG.join('|')") or ""
    except Exception as exc:  # noqa: BLE001
        return f"FAIL(js {type(exc).__name__})", ""
    keys = [k for k in str(log).split("|") if k]
    lower = {k.lower() for k in keys}
    # e.code is the physical key: KeyV / Delete / Escape (layout-independent)
    good = ok and "keyv" in lower and "delete" in lower and "escape" in lower
    detail = f"sent={sent}, last_error={last_err}, page saw: {keys!r}"
    return ("PASS" if good else "FAIL"), detail


def probe_fps(win, timeout: float = 40.0) -> str:
    """Run the page's ALL test inside the REAL shell and return its verdict."""
    try:
        win.evaluate_js("(function(){var b=document.getElementById('runBoth');"
                         "if(!b)return 'nobtn';b.click();return 'started';})()")
    except Exception as exc:  # noqa: BLE001
        return f"FAIL(start {type(exc).__name__})"
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(1.0)
        try:
            raw = win.evaluate_js(
                "window.__SPIKE_RESULTS ? JSON.stringify(window.__SPIKE_RESULTS) : null")
        except Exception:  # noqa: BLE001
            continue
        if not raw:
            continue
        try:
            data = json.loads(str(raw))
        except Exception:  # noqa: BLE001
            continue
        b = data.get("b", {}) or {}
        return (f"rt fps={b.get('fps')} p95={b.get('p95')}ms setup={b.get('setup_ms')}ms"
                f" | {data.get('verdict')}")
    return (f"FAIL(timeout — тест не завершився за {int(timeout)} с)")


def run_a(verify: bool = False):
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

    # 3A (01.12.2026): звичайне вікно Windows — НЕ frameless, НЕ topmost
    # (користувач: «не стояло зверху всіх вікон… як звичайне вікно Windows»).
    win = webview.create_window(TITLE, URL, width=1120, height=780, x=100, y=80,
                                frameless=False, resizable=True, on_top=False)
    win = cast("webview.Window", win)
    assert win is not None

    # 3A: закриття web-вікна → POST /api/web/closed → bridge повертає Tk.
    def _notify_closed():
        try:
            import urllib.request
            urllib.request.urlopen(
                urllib.request.Request(
                    URL.rstrip("/") + "/api/web/closed",
                    data=b"{}",
                    headers={"Content-Type": "application/json"},
                    method="POST"),
                timeout=2)
        except Exception:  # noqa: BLE001 — bridge мертвий/спайк-сервер: мовчки
            pass

    win.events.closed += _notify_closed

    loaded = {"v": False}
    win.events.loaded += lambda: loaded.__setitem__("v", True)

    # Blank-on-restore guard (08.12.2026): Windows-бекенд pywebview НЕ шле
    # events.restored (є лише в cocoa/gtk), а WebView2 після довгого
    # згорнутого стану/сну втрачає поверхню рендеру → біле вікно (живий
    # інцидент: 3.7 год згорнутим, PrintWindow 95% білого). Живий замір:
    # reload НЕ лікує (композитор лишається білим), а resize-nudge на 1px і
    # назад повертає рендер (white 0.953 → 0.002) без втрати стану сторінки.
    # Тому на переході згорнуто→відновлено робимо SetWindowPos-nudge.
    def _restore_watch():
        hwnd = 0
        for _ in range(50):
            time.sleep(0.1)
            hwnd = find_hwnd_by_title(TITLE)
            if hwnd:
                break
        if not hwnd:
            return
        SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010
        was_iconic = False
        while True:
            time.sleep(0.5)
            try:
                if not u32.IsWindow(hwnd):
                    return
                iconic = bool(u32.IsIconic(hwnd))
            except Exception:  # noqa: BLE001
                return
            if was_iconic and not iconic:
                try:
                    time.sleep(0.4)          # дочекатись кінця restore-анімації
                    r = wintypes.RECT()
                    u32.GetWindowRect(hwnd, ctypes.byref(r))
                    x, y = r.left, r.top
                    w, hh = r.right - r.left, r.bottom - r.top
                    u32.SetWindowPos(hwnd, 0, x, y, w + 1, hh,
                                     SWP_NOZORDER | SWP_NOACTIVATE)
                    time.sleep(0.15)
                    u32.SetWindowPos(hwnd, 0, x, y, w, hh,
                                     SWP_NOZORDER | SWP_NOACTIVATE)
                except Exception:  # noqa: BLE001
                    return
            was_iconic = iconic

    if not (verify or AUTO):
        threading.Thread(target=_restore_watch, daemon=True).start()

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
        # 3A: тепер очікуємо ЗВИЧАЙНЕ вікно — caption Є, topmost НЕМА
        # (Stage 1 gate закритий; раніше було frameless=True/on_top=True).
        checks["frameless"] = "PASS" if has_caption(hwnd) else "FAIL(no caption)"
        notes["frameless"] = "pywebview frameless=False (normal window)" + (
            "" if has_caption(hwnd) else " — caption missing")

        checks["topmost"] = "PASS" if not is_topmost(hwnd) else "FAIL(topmost set)"
        notes["topmost"] = "pywebview on_top=False (normal z-order)" + (
            "" if not is_topmost(hwnd) else " — still topmost")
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

        # objective probes run in EVERY mode (the window is alive right now) —
        # no human can answer a y/n prompt when the runner's stdin is a dead pipe
        try:
            notes["page_js"] = ("e.code" if win.evaluate_js(
                "document.documentElement.innerHTML.indexOf('e.code')>=0") else "OLD e.key")
        except Exception as exc:  # noqa: BLE001
            notes["page_js"] = f"fail {type(exc).__name__}"
        st, detail = probe_keys(win, hwnd)
        checks["hotkeys"] = st
        notes["hotkeys"] = detail
        notes["fps_real"] = probe_fps(win)

        if verify or AUTO:
            try:
                finish("a", "A — pywebview", "pywebview 6.1 + WebView2", checks, notes)
            finally:
                time.sleep(0.3)
                try:
                    win.destroy()
                except Exception as exc:  # noqa: BLE001
                    print(f"[A] destroy failed: {type(exc).__name__}: {exc}")
            return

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

    if AUTO or verify:
        stop_server(True)
        finish("a", "A — pywebview", "pywebview 6.1 + WebView2", checks, notes)
        return

    stop_server(True)
    if checks.get("hotkeys") == "manual":            # probe thread never ran
        checks["hotkeys"] = "FAIL(probe не виконався)"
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
        ans = ask("[B] V/Del/Esc працюють? (y/n)")
        checks["hotkeys"] = ("manual (відповіді нема — консоль не інтерактивна)" if not ans
                             else "PASS" if ans.lower().startswith("y") else "FAIL")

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
        ans1 = ask("[C] сторінка з топбаром і палітрою відкрилась? (y/n)")
        ans2 = ask("[C] V/Del/Esc міняють статус-бар? (y/n)")
        checks["js_alive"] = ("manual (відповіді нема)" if not ans1
                              else "PASS" if ans1.lower().startswith("y") else "FAIL")
        checks["hotkeys"] = ("manual (відповіді нема)" if not ans2
                             else "PASS" if ans2.lower().startswith("y") else "FAIL")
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
        ns = rows[t].get("notes") or {}
        if ns:
            print(f"\n{labels[t]} notes:")
            for k, v in ns.items():
                print(f"    {k}: {v}")
    print()
    for t in sorted(rows):
        chk = rows[t]["checks"]
        fits = all(not str(v).startswith("FAIL") and v != "N/A (нема свого HWND)"
                   for v in chk.values())
        manual = [v for v in chk.values() if not str(v).startswith("PASS")]
        if not fits:
            verdict = "перевір уважно — див. пункти FAIL вище"
        elif manual:
            verdict = f"SHELL FITS ({len(manual)} ручних пунктів)"
        else:
            verdict = "SHELL FITS (усі пункти PASS)"
        print(f"{labels[t]:<8} verdict: {verdict}")


if __name__ == "__main__":
    args = [a.lower() for a in sys.argv[1:]] or ["report"]
    for a in args:
        if a in ("auto", "strip", "verify"):      # modifiers, not candidates
            continue
        if a == "a":
            run_a(verify="verify" in args)
        elif a == "b":
            run_b(strip="strip" in args)
        elif a == "c":
            run_c()
        elif a == "report":
            report()
        else:
            print(__doc__)
            break
