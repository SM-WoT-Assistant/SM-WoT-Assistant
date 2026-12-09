"""SM WoT Assistant - web shell (pywebview).

Окремий процес, що показує веб-UI (bridge на 127.0.0.1, Етап 8).
Запускається основним застосунком автоматично; у розробці - вручну:
    python web_shell.py [url]

Обов'язки:
  * нормальне Windows-вікно (не frameless, не topmost), заголовок
    "SM WoT Assistant" - програма поводиться як звичайна;
  * після loaded - реєструє власний HWND на /api/web/shell_hwnd
    (main ховає/відновлює вікно для трею та бою);
  * closed -> POST /api/web/closed (сервер вирішує: трей чи restore Tk);
  * blank-on-restore guard (WebView2 після довгого згортання лишає білу
    поверхню; resize-nudge на 1px повертає рендер - вимір 08.12.2026);
  * watchdog: якщо bridge-порт закрився (головний процес помер) - вихід,
    без сирітських вікон.
"""
import ctypes
import json
import os
import socket
import sys
import threading
import time
import urllib.request
from ctypes import wintypes
from urllib.parse import urlparse

TITLE = "SM WoT Assistant"
DEFAULT_URL = "http://127.0.0.1:8789/"
URL = (sys.argv[1] if len(sys.argv) > 1
       else os.environ.get("SMWEB_URL", DEFAULT_URL))

_u32 = ctypes.windll.user32


def _post(path, payload=None, timeout=2):
    try:
        urllib.request.urlopen(urllib.request.Request(
            URL.rstrip("/") + path,
            data=json.dumps(payload or {}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"), timeout=timeout)
    except Exception:
        pass


def _find_own_window():
    """HWND власного top-level вікна (титул + PID цього процесу)."""
    pid = os.getpid()
    found = []
    EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                  ctypes.c_void_p)

    def _cb(hwnd, _lp):
        buf = ctypes.create_unicode_buffer(256)
        try:
            _u32.GetWindowTextW(hwnd, buf, 256)
            if buf.value.startswith(TITLE):
                p = wintypes.DWORD()
                _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
                if int(p.value) == pid:
                    found.append(hwnd)
        except Exception:
            pass
        return True

    try:
        _u32.EnumWindows(EnumProc(_cb), 0)
    except Exception:
        return 0
    return found[0] if found else 0


def _restore_watch(hwnd):
    """Blank-on-restore guard: resize-nudge на переході згорнуто->відновлено.
    Windows-версія pywebview не має events.restored; без нуджа WebView2
    лишає білу поверхню (reload НЕ лікує, лише resize)."""
    SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010
    was_iconic = False
    while True:
        time.sleep(0.5)
        try:
            if not _u32.IsWindow(hwnd):
                return
            iconic = bool(_u32.IsIconic(hwnd))
        except Exception:
            return
        if was_iconic and not iconic:
            try:
                time.sleep(0.4)   # дочекатися restore-анімації
                r = wintypes.RECT()
                _u32.GetWindowRect(hwnd, ctypes.byref(r))
                x, y = r.left, r.top
                w, h = r.right - r.left, r.bottom - r.top
                _u32.SetWindowPos(hwnd, 0, x, y, w + 1, h,
                                  SWP_NOZORDER | SWP_NOACTIVATE)
                time.sleep(0.15)
                _u32.SetWindowPos(hwnd, 0, x, y, w, h,
                                  SWP_NOZORDER | SWP_NOACTIVATE)
            except Exception:
                return
        was_iconic = iconic


def _watchdog():
    """Головний процес помер (bridge-порт закрито) -> закритися."""
    try:
        pu = urlparse(URL)
        host = pu.hostname or "127.0.0.1"
        port = pu.port or 8789
    except Exception:
        return
    time.sleep(20)
    misses = 0
    while True:
        time.sleep(5)
        try:
            s = socket.create_connection((host, port), timeout=3)
            s.close()
            misses = 0
        except OSError:
            misses += 1
            if misses >= 6:   # ~30с без bridge
                os._exit(0)


def main():
    try:
        import webview
    except Exception as e:  # noqa: BLE001
        print(f"[SHELL] pywebview unavailable: {e}")
        raise SystemExit(1)

    win = webview.create_window(
        TITLE, URL, width=1200, height=820, x=90, y=60,
        frameless=False, resizable=True, on_top=False,
        min_size=(900, 620))
    assert win is not None

    def _on_loaded():
        hwnd = _find_own_window()
        if hwnd:
            _post("/api/web/shell_hwnd", {"hwnd": hwnd})
            threading.Thread(target=_restore_watch, args=(hwnd,),
                             daemon=True).start()
            threading.Thread(target=_watchdog, daemon=True).start()
        else:
            print("[SHELL] own HWND not found")

    def _on_closed():
        _post("/api/web/closed")

    win.events.loaded += _on_loaded
    win.events.closed += _on_closed
    webview.start()


if __name__ == "__main__":
    main()
