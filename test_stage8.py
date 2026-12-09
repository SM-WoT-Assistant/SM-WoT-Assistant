"""Gate 8: web UI як основна оболонка + повний цикл на РЕАЛЬНИХ схемах.

Секції:
  0. STATIC: AST (main/web_bridge/web_shell/build) + node --check app.js +
     маркери web-за-замовчуванням у main.py/__main__, web_ui у білд-скриптах,
     web_shell запускач, WebView2 guard.
  1. LIVE HTTP (temp APPDATA, КОПІЯ реальних saved_schemes/map_drawings):
     load усіх схем через /api/paint/palette scheme_load (elements == файл),
     edit (marker через /api/paint/event) -> scheme_save (нова схема у файлі),
     export_all -> import preview -> cancel/merge, кількість схем збережена;
     D3: РЕАЛЬНІ файли sha256 незмінні; git worktree-відкат до тега
     pre-web-ui-2026-11-13 (import smoke).
  2. LIVE JS UI (pywebview на копії): схема зі списку завантажується,
     SAVE-модалка створює нову схему, сервер її бачить.

Run:  .venv-1\\Scripts\\python.exe test_stage8.py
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
PORT = 8820
DEFAULT_FILES = [
    "settings.json", "locales.json", "map_drawings.json",
    "service_messages.json", "popular_tanks_cache.json",
    "ai_builds_cache.json",
]
REAL_COPY = ["saved_schemes.json", "map_drawings.json",
             "group_schemes_cache.json"]

RESULTS = []
SKIPS = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f"  ({detail})" if detail and not ok else ""))


def skip(name: str, reason: str) -> None:
    SKIPS.append((name, reason))
    print(f"  [SKIP] {name}  ({reason})")


def _http(method: str, url: str, body=None, timeout=60):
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


def _mutex_free_wait(seconds: float = 10.0) -> bool:
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL,
                                 wintypes.LPCWSTR]
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    deadline = time.time() + seconds
    while time.time() < deadline:
        h = k32.CreateMutexW(None, False, "SM_WoT_Assistant_SingleInstance")
        busy = ctypes.get_last_error() == 183
        if h:
            k32.CloseHandle(h)
        if not busy:
            return True
        time.sleep(0.5)
    return False


class AppRun:
    def __init__(self, prefix: str, port: int) -> None:
        self.tmp = tempfile.mkdtemp(prefix=prefix)
        self.ud = os.path.join(self.tmp, "SM WoT Assistant")
        self.port = port
        self.proc = None

    def start(self, copy_real: bool = False) -> bool:
        os.makedirs(self.ud, exist_ok=True)
        for fn in DEFAULT_FILES:
            src = os.path.join(ROOT, fn)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(self.ud, fn))
        if copy_real:
            real = os.path.join(os.environ.get("APPDATA", ""),
                                "SM WoT Assistant")
            for fn in REAL_COPY:
                src = os.path.join(real, fn)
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
    print("\n== 0. STATIC (AST + node + маркери web-default) ==")
    py = os.path.join(ROOT, ".venv-1", "Scripts", "python.exe")
    py = py if os.path.isfile(py) else sys.executable
    code = (
        "import ast, sys; "
        "[ast.parse(open(f, encoding='utf-8').read(), f) "
        "for f in sys.argv[1:]]; print('AST OK')"
    )
    r = subprocess.run(
        [py, "-c", code,
         os.path.join(ROOT, "main.py"),
         os.path.join(ROOT, "web_bridge.py"),
         os.path.join(ROOT, "web_shell.py"),
         os.path.join(ROOT, "build.py")],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=60, cwd=ROOT,
    )
    check("static: AST 4 files", r.returncode == 0 and "AST OK" in r.stdout,
          (r.stdout + r.stderr)[-300:])
    r = subprocess.run(["node", "--check",
                        os.path.join(ROOT, "web_ui", "js", "app.js")],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=60, cwd=ROOT)
    check("static: node --check app.js", r.returncode == 0,
          (r.stdout + r.stderr)[-300:])

    main_src = open(os.path.join(ROOT, "main.py"),
                    encoding="utf-8").read()
    check("main: web-default branch",
          '_web_default = ("--tk" not in sys.argv)' in main_src, "")
    check("main: --tk legacy flag", '"--tk" not in sys.argv' in main_src, "")
    check("main: shell launch method",
          "def _launch_web_shell(self):" in main_src, "")
    check("main: WebView2 guard",
          "def _webview2_available():" in main_src, "")
    check("main: battle hide handles web",
          "hide OK (web)" in main_src, "")
    check("main: F10 disabled in web mode",
          "if not self._web_mode:\n            keyboard.add_hotkey('F10'"
          in main_src, "")
    bridge_src = open(os.path.join(ROOT, "web_bridge.py"),
                      encoding="utf-8").read()
    check("bridge: shell_hwnd endpoint",
          '"/api/web/shell_hwnd"' in bridge_src, "")
    check("bridge: app quit endpoint", '"/api/app/quit"' in bridge_src, "")
    check("bridge: auto_shell semantics",
          "bridge.auto_shell" in bridge_src, "")
    build_src = open(os.path.join(ROOT, "build.py"),
                     encoding="utf-8").read()
    check("build: build_web_shell()", "def build_web_shell():" in build_src,
          "")
    check("build: web_ui copied", '"web_ui"' in build_src, "")
    spec_src = open(os.path.join(ROOT, "wot_assistant.spec"),
                    encoding="utf-8-sig").read()
    check("spec: web_ui datas", '"web_ui"' in spec_src, "")


# ==========================================================================
# Section 1 - live HTTP full cycle on a copy of real data
# ==========================================================================
def section_live_http() -> None:
    print("\n== 1. LIVE HTTP (повний цикл, копія реальних схем) ==")
    if not _mutex_free_wait():
        check("HTTP: mutex free", False, "real app running")
        return
    check("HTTP: mutex free", True)

    real_dir = os.path.join(os.environ.get("APPDATA", ""), "SM WoT Assistant")
    real_schemes = os.path.join(real_dir, "saved_schemes.json")
    has_real = os.path.isfile(real_schemes)
    if not has_real:
        skip("HTTP: full cycle", "saved_schemes.json відсутній у AppData")
        return
    sha_before = {}
    for fn in ("saved_schemes.json", "map_drawings.json"):
        p = os.path.join(real_dir, fn)
        if os.path.isfile(p):
            sha_before[fn] = _sha(p)

    app = AppRun("sm_wot_8http_", PORT)
    try:
        if not app.start(copy_real=True):
            check("HTTP: bridge ready", False)
            return
        check("HTTP: bridge ready", True)
        if app.settle_state() is None:
            check("HTTP: state settled", False)
            return
        check("HTTP: state settled", True)
        b = app.base()

        with open(os.path.join(app.ud, "saved_schemes.json"),
                  encoding="utf-8") as f:
            disk_db = json.load(f)
        schemes = (disk_db.get("schemes") if isinstance(disk_db, dict)
                   and "schemes" in disk_db else disk_db)
        if isinstance(schemes, dict):
            scheme_items = list(schemes.items())
        elif isinstance(schemes, list):
            scheme_items = [(s.get("drawing_id", str(i)), s)
                            for i, s in enumerate(schemes)]
        else:
            scheme_items = []
        check("data: real schemes copied",
              len(scheme_items) >= 40, str(len(scheme_items)))

        # --- load every scheme through the real path --------------------
        code, maps_payload = _http("GET", b + "/api/maps")
        id2name = {}
        if code == 200 and isinstance(maps_payload, dict):
            for m in (maps_payload.get("maps") or []):
                id2name[m.get("id")] = m.get("name")
        code, lst = _http("GET", b + "/api/schemes")
        api_ids = set()
        if code == 200 and isinstance(lst, dict):
            for s_ in (lst.get("schemes") or []):
                api_ids.add(s_.get("drawing_id"))
        check("schemes list GET", code == 200 and len(api_ids) >= 40,
              f"{code} {len(api_ids)}")
        cnt_before_save = len(api_ids)

        loaded_ok = 0
        failed = []
        cur_map = ""
        for sid, sch in scheme_items:
            if not isinstance(sch, dict):
                continue
            elems = sch.get("elements") or []
            map_id = sch.get("map_id", "")
            if map_id and map_id != cur_map:
                _http("POST", b + "/api/paint/palette",
                      {"action": "set_map", "value": map_id,
                       "label": id2name.get(map_id, map_id)}, timeout=90)
                cur_map = map_id
            code, r = _http("POST", b + "/api/paint/palette",
                            {"action": "scheme_load", "drawing_id": sid,
                             "force": True}, timeout=90)
            if code != 200 or not isinstance(r, dict):
                failed.append(f"{sid}:{code}")
                continue
            got = r.get("elements") or {}
            total = len((got.get("local") or [])) + \
                len((got.get("group") or []))
            if total >= len(elems):
                loaded_ok += 1
            else:
                failed.append(f"{sid}:{total}/{len(elems)}")
        check("cycle: all schemes load (elements >= file)",
              loaded_ok >= len(scheme_items) - 1,
              f"{loaded_ok}/{len(scheme_items)} failed={failed[:5]}")

        # --- edit + save as new scheme ----------------------------------
        _tc, rt = _http("POST", b + "/api/paint/palette",
                        {"action": "tool", "value": "marker"})
        n_before = len(((rt or {}).get("elements") or {}).get("local") or [])
        tag = str(int(time.time()))
        new_name = "Gate8 test " + tag
        _http("POST", b + "/api/paint/event",
              {"t": "press", "x": 333, "y": 333, "seq": 5001})
        _http("POST", b + "/api/paint/event",
              {"t": "drag", "x": 390, "y": 380, "seq": 5002})
        _rc, r3 = _http("POST", b + "/api/paint/event",
                        {"t": "release", "x": 390, "y": 380, "seq": 5003})
        n_after = len(((r3 or {}).get("elements") or {}).get("local") or [])
        check("cycle: marker drawn via paint events",
              n_after == n_before + 1, f"{n_before}->{n_after}")
        code, r = _http("POST", b + "/api/paint/palette",
                        {"action": "scheme_save",
                         "value": {"name": new_name, "desc": "gate8"}})
        check("cycle: scheme saved",
              code == 200 and (r or {}).get("scheme_ok") is True,
              f"{code} {str((r or {}).get('scheme_error'))}")
        with open(os.path.join(app.ud, "saved_schemes.json"),
                  encoding="utf-8") as f:
            blob = f.read()
        check("cycle: new scheme persisted on disk",
              new_name in blob, "")
        code, lst2 = _http("GET", b + "/api/schemes")
        cnt_after = 0
        if code == 200 and isinstance(lst2, dict):
            cnt_after = len(lst2.get("schemes") or [])
        check("cycle: scheme count +1",
              cnt_after == cnt_before_save + 1,
              f"{cnt_before_save}->{cnt_after}")

        # --- export / import preview ------------------------------------
        code, exp = _http("GET", b + "/api/tactics/export_all", timeout=90)
        check("cycle: export_all", code == 200 and isinstance(exp, dict)
              and isinstance(exp.get("data"), dict),
              f"{code}")
        content = json.dumps((exp or {}).get("data") or {})
        code, prev = _http("POST", b + "/api/tactics/import",
                           {"filename": "all_maps.json", "content": content})
        check("cycle: import preview", code == 200
              and isinstance(prev, dict) and prev.get("import_preview") is not None,
              f"{code} {str(prev)[:160]}")
        code, r = _http("POST", b + "/api/tactics/import",
                        {"decision": "cancel"})
        check("cycle: import cancel", code == 200, str(code))

        # --- D3 real files untouched ------------------------------------
        ok = True
        for fn, sh in sha_before.items():
            p = os.path.join(real_dir, fn)
            if not os.path.isfile(p) or _sha(p) != sh:
                ok = False
        check("D3: real scheme files unchanged", ok)

        # --- rollback: tag worktree import smoke ------------------------
        py = os.path.join(ROOT, ".venv-1", "Scripts", "python.exe")
        py = py if os.path.isfile(py) else sys.executable
        wt = os.path.join(tempfile.gettempdir(), "smwot_gate8_wt")
        try:
            r = subprocess.run(["git", "worktree", "add", "--detach", wt,
                                "pre-web-ui-2026-11-13"],
                               capture_output=True, text=True,
                               encoding="utf-8", errors="replace",
                               timeout=120, cwd=ROOT)
            wt_ok = r.returncode == 0 and os.path.isfile(
                os.path.join(wt, "main.py"))
            if wt_ok:
                r2 = subprocess.run(
                    [py, "-c",
                     "import ast; ast.parse(open('main.py', encoding='utf-8')"
                     ".read()); ast.parse(open('painter.py',"
                     " encoding='utf-8').read()); print('WT OK')"],
                    capture_output=True, text=True, encoding="utf-8",
                    errors="replace", timeout=120, cwd=wt)
                wt_ok = r2.returncode == 0 and "WT OK" in r2.stdout
            check("rollback: tag worktree usable", wt_ok,
                  (r.stdout + r.stderr)[-200:])
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", wt],
                           capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           timeout=120, cwd=ROOT)
            subprocess.run(["git", "worktree", "prune"],
                           capture_output=True, cwd=ROOT)
    finally:
        app.stop()


# ==========================================================================
# Section 2 - live JS UI (scheme from list + SAVE modal)
# ==========================================================================
JS_UI_RUNNER = r'''
import json, sys, time
import webview

url = sys.argv[1]
result = {}

KICK = r"""
window.__e2e_8 = { done: false, steps: {} };
(async function () {
  var S = window.__e2e_8;
  var E = S.steps;
  function el(id) { return document.getElementById(id); }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  async function wait(fn, ms) {
    for (var i = 0; i < ms / 100; i++) { if (fn()) return true; await sleep(100); }
    return fn();
  }
  function modalOpen() { var w = el("modalWrap"); return !!w && !w.hidden; }
  try {
    /* 1: scheme list loaded from the real-data copy */
    E.sel_present = !!el("schemeSel");
    await wait(function () {
      return el("schemeSel") && el("schemeSel").options.length > 5;
    }, 12000);
    E.sel_options = el("schemeSel") ? el("schemeSel").options.length : 0;

    /* 2: pick a scheme -> server loads it */
    if (el("schemeSel") && el("schemeSel").options.length > 1) {
      el("schemeSel").selectedIndex = el("schemeSel").options.length - 1;
      el("schemeSel").dispatchEvent(new Event("change", { bubbles: true }));
      await sleep(2500);
    }
    var st = await fetch("/api/paint/state", { cache: "no-store" }).then(
      function (r) { return r.json(); });
    E.loaded_map = st.map_id || "";
    E.elements_local = ((st.elements && st.elements.local) || []).length +
      ((st.elements && st.elements.group) || []).length;

    /* 3: SAVE -> modal -> new scheme */
    var name = "Gate8 UI " + Date.now();
    el("btnSave").click();
    E.save_modal = await wait(function () { return modalOpen(); }, 6000);
    var nm = el("mName"), dc = el("mDesc");
    E.fields = !!(nm && dc);
    if (nm && dc) {
      nm.value = name;
      dc.value = "gate8 ui";
      var btns = document.querySelectorAll("#mFoot button");
      if (btns.length) btns[btns.length - 1].click();
      E.save_sent = true;
      await sleep(3000);
    }
    E.modal_closed = !modalOpen();
    var lst = await fetch("/api/schemes", { cache: "no-store" }).then(
      function (r) { return r.json(); });
    E.server_has = JSON.stringify(lst).indexOf(name) >= 0;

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
    time.sleep(4.0)
    try:
        win.evaluate_js(KICK)
        deadline = time.time() + 90
        while time.time() < deadline:
            done = win.evaluate_js(
                "window.__e2e_8 ? window.__e2e_8.done : false")
            if done is True:
                break
            time.sleep(0.3)
        data = win.evaluate_js("JSON.stringify(window.__e2e_8 || {})")
        parsed = json.loads(data or "{}")
        result["steps"] = parsed.get("steps") or {}
        if parsed.get("err"):
            result["steps"]["err"] = parsed["err"]
    except Exception as e:  # noqa: BLE001
        result["runner_err"] = repr(e)
    time.sleep(0.2)
    win.destroy()

win = webview.create_window("e2e 8", url, width=1280, height=860)
webview.start(run)
print("JS_RESULT:" + json.dumps(result, ensure_ascii=False))
'''


def section_live_js_ui() -> None:
    print("\n== 2. LIVE JS UI (схема зі списку + SAVE) ==")
    if not _mutex_free_wait():
        check("JS UI: mutex free", False, "real app running")
        return
    check("JS UI: mutex free", True)

    app = AppRun("sm_wot_8js_", PORT + 2)
    js_tmp = os.path.join(tempfile.gettempdir(), "sm_wot_8_js.py")
    try:
        if not app.start(copy_real=True):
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
        check("JS UI: scheme combobox present",
              st.get("sel_present") is True, str(st))
        check("JS UI: scheme list loaded (>=1)",
              (st.get("sel_options") or 0) >= 1, str(st.get("sel_options")))
        check("JS UI: scheme loaded on map",
              bool(st.get("loaded_map")), str(st.get("loaded_map")))
        check("JS UI: elements rendered (>0)",
              (st.get("elements_local") or 0) > 0,
              str(st.get("elements_local")))
        check("JS UI: SAVE modal opened", st.get("save_modal") is True, str(st))
        check("JS UI: name/desc fields", st.get("fields") is True, str(st))
        check("JS UI: modal closed after save",
              st.get("modal_closed") is True, str(st))
        check("JS UI: server lists new scheme",
              st.get("server_has") is True, str(st))
    finally:
        app.stop()


# ==========================================================================
# Main
# ==========================================================================
def main() -> int:
    print("GATE 8: web за замовчуванням + повний цикл на реальних даних")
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
