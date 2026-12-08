"""Gate 7: web UI remaining features (settings / identity / help / group sync).

Sections:
  0. STATIC: AST (web_bridge/main/help_system) + node --check (app.js).
  1. LIVE HTTP (temp APPDATA): /api/settings get+set (persisted to temp
     settings.json), bad key 400, /api/identity shape, nick_available
     validation, /api/help structure (2 columns, sections, rows),
     groups sync_apply/sync_deleted guards, web/minimize|close 404 when no
     shell. Real files keep sha256 (D3).
  2. LIVE JS UI (pywebview shell): gear -> settings modal (5 checkboxes,
     toggle persisted), F1 -> help overlay, identity modal (auth fields),
     group sync modal (Update/Later), deleted-scheme modal (Remove).

Run:  .venv-1\\Scripts\\python.exe test_stage7.py
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = 8817
DEFAULT_FILES = [
    "settings.json", "locales.json", "map_drawings.json",
    "service_messages.json", "popular_tanks_cache.json",
    "ai_builds_cache.json",
]

RESULTS = []
SKIPS = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f"  ({detail})" if detail and not ok else ""))


def skip(name: str, reason: str) -> None:
    SKIPS.append((name, reason))
    print(f"  [SKIP] {name}  ({reason})")


def _http(method: str, url: str, body=None, timeout=30):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(raw) if raw else None
        except Exception:  # noqa: BLE001
            parsed = raw
        return e.code, parsed


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def _mutex_busy() -> bool:
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL,
                                 wintypes.LPCWSTR]
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k32.CreateMutexW(None, False, "SM_WoT_Assistant_SingleInstance")
    busy = ctypes.get_last_error() == 183
    if h:
        k32.CloseHandle(h)
    return busy


class AppRun:
    def __init__(self, prefix: str, port: int) -> None:
        self.tmp = tempfile.mkdtemp(prefix=prefix)
        self.ud = os.path.join(self.tmp, "SM WoT Assistant")
        self.port = port
        self.proc = None

    def start(self) -> bool:
        os.makedirs(self.ud, exist_ok=True)
        for fn in DEFAULT_FILES:
            src = os.path.join(ROOT, fn)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(self.ud, fn))
        open(os.path.join(self.ud, "verified.marker"), "w").close()
        env = dict(os.environ, APPDATA=self.tmp)
        self.proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "main.py"),
             "--web", f"--web-port={self.port}"],
            cwd=ROOT, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        for _ in range(60):
            time.sleep(0.5)
            if self.proc.poll() is not None:
                return False
            try:
                _http("GET", self.base() + "/api/paint/state", timeout=3)
                return True
            except (urllib.error.URLError, OSError, ValueError):
                continue
        return False

    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def settle_state(self):
        st = None
        for _ in range(80):
            code, st = _http("GET", self.base() + "/api/state", timeout=3)
            if code == 200 and isinstance(st, dict) and st.get("map"):
                time.sleep(1.0)
                return st
            time.sleep(0.5)
        return None

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.kill()
            except Exception:  # noqa: BLE001
                pass
        shutil.rmtree(self.tmp, ignore_errors=True)


# ==========================================================================
# Section 0 - static
# ==========================================================================
def section_static() -> None:
    print("\n== 0. STATIC (AST + node --check) ==")
    py = os.path.join(ROOT, ".venv-1", "Scripts", "python.exe")
    py = py if os.path.isfile(py) else sys.executable
    code = (
        "import ast, sys; "
        "[ast.parse(open(f, encoding='utf-8').read(), f) "
        "for f in sys.argv[1:]]; print('AST OK')"
    )
    r = subprocess.run(
        [py, "-c", code,
         os.path.join(ROOT, "web_bridge.py"),
         os.path.join(ROOT, "main.py"),
         os.path.join(ROOT, "help_system.py")],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=60, cwd=ROOT,
    )
    check("static: AST 3 files", r.returncode == 0 and "AST OK" in r.stdout,
          (r.stdout + r.stderr)[-300:])
    r = subprocess.run(["node", "--check",
                        os.path.join(ROOT, "web_ui", "js", "app.js")],
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace",
                       timeout=60, cwd=ROOT)
    check("static: node --check app.js", r.returncode == 0,
          (r.stdout + r.stderr)[-300:])


# ==========================================================================
# Section 1 - live HTTP
# ==========================================================================
def section_live_http() -> None:
    print("\n== 1. LIVE HTTP (temp APPDATA) ==")
    if _mutex_busy():
        check("HTTP: mutex free", False, "real app running")
        return
    check("HTTP: mutex free", True)

    real_dir = os.path.join(os.environ.get("APPDATA", ""), "SM WoT Assistant")
    sha_before = {}
    for fn in ("saved_schemes.json", "map_drawings.json"):
        p = os.path.join(real_dir, fn)
        if os.path.isfile(p):
            sha_before[fn] = _sha(p)

    app = AppRun("sm_wot_7http_", PORT)
    try:
        if not app.start():
            check("HTTP: bridge ready", False)
            return
        check("HTTP: bridge ready", True)
        if app.settle_state() is None:
            check("HTTP: state settled", False)
            return
        check("HTTP: state settled", True)
        b = app.base()

        # --- /api/settings ---------------------------------------------
        code, s = _http("GET", b + "/api/settings")
        check("settings GET 200", code == 200 and isinstance(s, dict),
              f"{code} {str(s)[:200]}")
        s = s if isinstance(s, dict) else {}
        skeys = ("auto_window_size", "auto_update", "launch_on_game_start",
                 "start_minimized", "close_with_game", "wot_path", "version")
        check("settings keys", all(k in s for k in skeys),
              str([k for k in skeys if k not in s]))
        check("settings version non-empty", bool(s.get("version")),
              str(s.get("version")))

        code, r = _http("POST", b + "/api/settings",
                        {"key": "auto_update", "value": False})
        check("settings set auto_update",
              code == 200 and (r or {}).get("ok") is True
              and (r or {}).get("value") is False, f"{code} {str(r)[:200]}")
        code, s2 = _http("GET", b + "/api/settings")
        check("settings persisted in API",
              (s2 or {}).get("auto_update") is False,
              str((s2 or {}).get("auto_update")))
        try:
            with open(os.path.join(app.ud, "settings.json"),
                      encoding="utf-8") as f:
                disk = json.load(f)
            check("settings persisted on disk",
                  disk.get("auto_update") is False,
                  str(disk.get("auto_update")))
        except Exception as e:  # noqa: BLE001
            check("settings persisted on disk", False, repr(e))

        code, r = _http("POST", b + "/api/settings",
                        {"key": "close_with_game", "value": True})
        check("settings set close_with_game",
              code == 200 and (r or {}).get("ok") is True, f"{code}")
        code, r = _http("POST", b + "/api/settings",
                        {"key": "bogus_key", "value": True})
        check("settings bad key 400", code == 400, str(code))

        # --- /api/identity ---------------------------------------------
        code, i = _http("GET", b + "/api/identity")
        check("identity GET 200", code == 200 and isinstance(i, dict),
              f"{code} {str(i)[:200]}")
        i = i if isinstance(i, dict) else {}
        check("identity keys",
              all(k in i for k in ("registered", "connected", "nickname")),
              str(list(i.keys())))
        check("identity temp not registered", i.get("registered") is False,
              str(i.get("registered")))
        code, _ = _http("GET", b + "/api/identity/nick_available?nick=a")
        check("nick_available too short 400", code == 400, str(code))
        code, na = _http("GET",
                         b + "/api/identity/nick_available?nick=zz_q7_test")
        if code == 200:
            check("nick_available live answer",
                  isinstance(na, dict) and "available" in na, str(na)[:200])
        else:
            skip("nick_available live answer",
                 f"network unavailable ({code})")
        code, r = _http("POST", b + "/api/identity", {"action": "bogus"})
        check("identity bad action 400", code == 400, str(code))

        # --- /api/help --------------------------------------------------
        code, h = _http("GET", b + "/api/help")
        check("help GET 200", code == 200 and isinstance(h, dict),
              f"{code} {str(h)[:200]}")
        h = h if isinstance(h, dict) else {}
        cols = h.get("columns") or []
        check("help 2 columns", len(cols) == 2, str(len(cols)))
        rows = sum(1 for c in cols for it in (c or []) if it.get("row"))
        secs = sum(1 for c in cols for it in (c or []) if it.get("section"))
        check("help rows >= 30", rows >= 30, str(rows))
        check("help sections >= 6", secs >= 6, str(secs))
        check("help title + disclaimer",
              bool(h.get("title")) and bool(h.get("disclaimer")),
              str((h.get("title"), h.get("disclaimer")))[:200])

        # --- groups sync guards ----------------------------------------
        code, r = _http("POST", b + "/api/groups/sync_deleted",
                        {"action": "bogus", "ids": []})
        check("sync_deleted bad action 400", code == 400, str(code))
        code, r = _http("POST", b + "/api/groups/sync_deleted",
                        {"action": "remove", "ids": []})
        check("sync_deleted empty ok", code == 200 and (r or {}).get("ok"),
              f"{code} {str(r)[:200]}")
        code, r = _http("POST", b + "/api/groups/sync_apply",
                        {"pending": []})
        check("sync_apply empty ok", code in (200, 503),
              f"{code} {str(r)[:200]}")

        # --- web window endpoints (no shell in gate) -------------------
        code, r = _http("POST", b + "/api/web/minimize", {})
        check("web minimize 404 without shell", code == 404, str(code))
        code, r = _http("POST", b + "/api/web/close", {})
        check("web close 404 without shell", code == 404, str(code))

        # --- D3 ---------------------------------------------------------
        ok = True
        for fn, sh in sha_before.items():
            p = os.path.join(real_dir, fn)
            if not os.path.isfile(p) or _sha(p) != sh:
                ok = False
        check("D3 real scheme files unchanged", ok)
    finally:
        app.stop()


# ==========================================================================
# Section 2 - live JS UI (pywebview shell)
# ==========================================================================
JS_UI_RUNNER = r'''
import json, sys, time
import webview

url = sys.argv[1]
result = {}

KICK = r"""
window.__e2e_7 = { done: false, steps: {} };
(async function () {
  var S = window.__e2e_7;
  var E = S.steps;
  function el(id) { return document.getElementById(id); }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  async function wait(fn, ms) {
    for (var i = 0; i < ms / 100; i++) { if (fn()) return true; await sleep(100); }
    return fn();
  }
  function modalOpen() { var w = el("modalWrap"); return !!w && !w.hidden; }
  function mTitle() { return el("mTitle") ? el("mTitle").textContent : ""; }
  try {
    /* 1: gear -> settings modal */
    E.gear_exists = !!el("btnGear");
    if (el("btnGear")) el("btnGear").click();
    E.settings_open = await wait(function () {
      return modalOpen() && mTitle() === "Settings";
    }, 5000);
    E.chk_count = document.querySelectorAll("#mBody .s7chk").length;
    E.path_row = !!document.querySelector("#mBody .s7path");
    E.links = document.querySelectorAll("#mBody .s7links a").length;
    var boxes = document.querySelectorAll("#mBody .s7chk input");
    E.chk_after = null;
    if (boxes.length >= 2) {
      boxes[1].click();              /* auto_update: on -> off */
      await sleep(900);
      E.chk_after = boxes[1].checked;
    }
    var fb = document.querySelectorAll("#mFoot button");
    if (fb.length) fb[0].click();    /* Close */
    E.settings_closed = await wait(function () { return !modalOpen(); }, 4000);

    /* 2: F1 -> help overlay */
    document.dispatchEvent(new KeyboardEvent("keydown",
      { code: "F1", bubbles: true }));
    E.help_open = await wait(function () {
      return modalOpen() && !!document.querySelector(".s7help");
    }, 6000);
    E.help_rows = document.querySelectorAll(".s7hrow").length;
    E.help_sections = document.querySelectorAll(".s7hsec").length;
    fb = document.querySelectorAll("#mFoot button");
    if (fb.length) fb[0].click();
    E.help_closed = await wait(function () { return !modalOpen(); }, 4000);

    /* 3: identity modal (temp APPDATA: not registered) */
    if (el("btnIdent")) el("btnIdent").click();
    E.ident_open = await wait(function () {
      return modalOpen() && (!!el("s7Nick") || !!el("s7ENick"));
    }, 8000);
    E.ident_fields = !!(el("s7Nick") && el("s7Pin"));
    fb = document.querySelectorAll("#mFoot button");
    if (fb.length) fb[fb.length - 1].click();   /* Cancel */
    E.ident_closed = await wait(function () { return !modalOpen(); }, 4000);

    /* 4: group sync modal (direct core call path) */
    if (window.s7OpenGroupSync) {
      window.s7OpenGroupSync([["id1", "105_germany", "officer", "Berlin"]]);
    }
    E.sync_open = await wait(function () {
      return modalOpen() && mTitle() === "Scheme Update Available";
    }, 4000);
    fb = document.querySelectorAll("#mFoot button");
    if (fb.length) fb[1].click();   /* Later */
    E.sync_closed = await wait(function () { return !modalOpen(); }, 4000);

    /* 5: deleted-scheme modal */
    if (window.s7OpenGroupDeleted) {
      window.s7OpenGroupDeleted(["x1"]);
    }
    E.del_open = await wait(function () {
      return modalOpen() && mTitle() === "Scheme Deleted";
    }, 4000);
    fb = document.querySelectorAll("#mFoot button");
    if (fb.length) fb[1].click();   /* Remove */
    E.del_action = await wait(function () { return !modalOpen(); }, 5000);

    E.done = true;
  } catch (e) {
    S.err = String(e && e.stack || e);
    E.done = true;
  }
})();
"""

result = {"runner_err": None, "steps": {}}


def run():
    global result
    time.sleep(4.0)   # boot + loadState + geometry
    try:
        win.evaluate_js(KICK)
        deadline = time.time() + 90
        while time.time() < deadline:
            done = win.evaluate_js(
                "window.__e2e_7 ? window.__e2e_7.done : false")
            if done is True:
                break
            time.sleep(0.3)
        data = win.evaluate_js("JSON.stringify(window.__e2e_7 || {})")
        parsed = json.loads(data or "{}")
        result["steps"] = parsed.get("steps") or {}
        if parsed.get("err"):
            result["steps"]["err"] = parsed["err"]
    except Exception as e:  # noqa: BLE001
        result["runner_err"] = repr(e)
    time.sleep(0.2)
    win.destroy()

win = webview.create_window("e2e 7", url, width=1280, height=860)
webview.start(run)
print("JS_RESULT:" + json.dumps(result, ensure_ascii=False))
'''


def section_live_js_ui() -> None:
    print("\n== 2. LIVE JS UI (settings/help/identity/sync modals) ==")
    # м'ютекс попереднього (HTTP) застосунку звільняється асинхронно після
    # kill — чекаємо до ~10с, інакше хибний FAIL "real app running"
    busy = True
    for _ in range(20):
        busy = _mutex_busy()
        if not busy:
            break
        time.sleep(0.5)
    if busy:
        check("JS UI: mutex free", False, "real app running")
        return
    check("JS UI: mutex free", True)

    real_dir = os.path.join(os.environ.get("APPDATA", ""), "SM WoT Assistant")
    sha_before = {}
    for fn in ("saved_schemes.json", "map_drawings.json"):
        p = os.path.join(real_dir, fn)
        if os.path.isfile(p):
            sha_before[fn] = _sha(p)

    app = AppRun("sm_wot_7js_", PORT + 2)
    js_tmp = os.path.join(tempfile.gettempdir(), "sm_wot_7_js.py")
    try:
        if not app.start():
            check("JS UI: bridge ready", False)
            return
        check("JS UI: bridge ready", True)
        if app.settle_state() is None:
            check("JS UI: state settled", False)
            return
        check("JS UI: state settled", True)

        with open(js_tmp, "w", encoding="utf-8") as f:
            f.write(JS_UI_RUNNER)
        venv_py = os.path.join(ROOT, ".venv-1", "Scripts", "python.exe")
        runner = venv_py if os.path.isfile(venv_py) else sys.executable
        shell = subprocess.run(
            [runner, js_tmp, app.base() + "/"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=220, cwd=ROOT,
        )
        out = (shell.stdout or "") + (shell.stderr or "")
        line = next((ln for ln in out.splitlines()
                     if ln.startswith("JS_RESULT:")), None)
        check("JS UI: shell ran the page E2E", line is not None, out[-500:])
        if not line:
            return
        res = json.loads(line[len("JS_RESULT:"):])
        check("JS UI: no runner error",
              not res.get("runner_err"), str(res.get("runner_err")))
        st = res.get("steps") or {}
        check("JS UI: no in-page error", not st.get("err"), str(st.get("err")))

        check("JS UI: gear button exists", st.get("gear_exists") is True, str(st))
        check("JS UI: settings modal opened",
              st.get("settings_open") is True, str(st))
        check("JS UI: 5 setting checkboxes",
              st.get("chk_count") == 5, str(st.get("chk_count")))
        check("JS UI: wot path row", st.get("path_row") is True, str(st))
        check("JS UI: settings links = 2",
              st.get("links") == 2, str(st.get("links")))
        check("JS UI: checkbox toggle applied",
              st.get("chk_after") is False, str(st.get("chk_after")))
        check("JS UI: settings modal closed",
              st.get("settings_closed") is True, str(st))
        try:
            with open(os.path.join(app.ud, "settings.json"),
                      encoding="utf-8") as f:
                disk = json.load(f)
            check("JS UI: auto_update persisted off",
                  disk.get("auto_update") is False,
                  str(disk.get("auto_update")))
        except Exception as e:  # noqa: BLE001
            check("JS UI: auto_update persisted off", False, repr(e))

        check("JS UI: help opened by F1",
              st.get("help_open") is True, str(st))
        check("JS UI: help rows >= 30",
              (st.get("help_rows") or 0) >= 30, str(st.get("help_rows")))
        check("JS UI: help sections >= 6",
              (st.get("help_sections") or 0) >= 6,
              str(st.get("help_sections")))
        check("JS UI: help closed", st.get("help_closed") is True, str(st))

        check("JS UI: identity modal opened",
              st.get("ident_open") is True, str(st))
        check("JS UI: identity fields nick+pin",
              st.get("ident_fields") is True, str(st))
        check("JS UI: identity modal closed",
              st.get("ident_closed") is True, str(st))

        check("JS UI: group sync modal opened",
              st.get("sync_open") is True, str(st))
        check("JS UI: group sync closed (Later)",
              st.get("sync_closed") is True, str(st))
        check("JS UI: deleted modal opened",
              st.get("del_open") is True, str(st))
        check("JS UI: deleted action done",
              st.get("del_action") is True, str(st))

        ok = True
        for fn, sh in sha_before.items():
            p = os.path.join(real_dir, fn)
            if not os.path.isfile(p) or _sha(p) != sh:
                ok = False
        check("JS UI D3: real scheme files unchanged", ok)
    finally:
        app.stop()


# ==========================================================================
# Main
# ==========================================================================
def main() -> int:
    print("GATE 7: settings / identity / help / group sync")
    section_static()
    section_live_http()
    section_live_js_ui()

    fails = [r for r in RESULTS if not r[1]]
    print("\n== RESULT: %d PASS, %d FAIL, %d SKIP ==" %
          (len(RESULTS) - len(fails), len(fails), len(SKIPS)))
    for name, _ok, detail in fails:
        print(f"  FAIL: {name}  {detail}")
    for name, reason in SKIPS:
        print(f"  SKIPPED: {name}  ({reason})")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
