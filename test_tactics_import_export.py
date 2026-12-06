"""Gate 5b: tactics import / export through the web bridge.

Sections:
  1. LIVE HTTP (temp APPDATA): export_current / export_all payloads equal the
     live drawing state; unified import preview -> replace / merge / cancel;
     single-map import with map mismatch; invalid payloads; D3 sha untouched.
  2. LIVE JS UI (real page, pywebview shell): #btnImport with a synthetic
     File (DataTransfer) -> preview modal -> Merge -> element imported;
     #btnExport / #btnExportAll -> "exported:" status.

Run:  .venv-1\\Scripts\\python.exe test_tactics_import_export.py
"""
from __future__ import annotations

import copy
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
PORT = 8795
DEFAULT_FILES = [
    "settings.json", "locales.json", "map_drawings.json",
    "service_messages.json", "popular_tanks_cache.json", "ai_builds_cache.json",
]

RESULTS = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f"  ({detail})" if detail and not ok else ""))


def _http(method: str, url: str, body=None, timeout=20):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return e.code, None


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def _dial(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _mutex_busy() -> bool:
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k32.CreateMutexW(None, False, "SM_WoT_Assistant_SingleInstance")
    busy = ctypes.get_last_error() == 183
    if h:
        k32.CloseHandle(h)
    return busy


def _element(x: float = 0.4) -> dict:
    return {
        "type": "marker", "coords": [x, x, x + 0.05, x + 0.05],
        "color": "#ff0000", "thickness": 3, "scale": 1.0, "norm": "img",
        "modes": [], "classes": [], "text": "",
    }


class AppRun:
    """Temp-APPDATA app instance used by the sections."""

    def __init__(self, prefix: str, port: int) -> None:
        self.prefix = prefix
        self.port = port
        self.tmp = tempfile.mkdtemp(prefix=prefix)
        self.ud = os.path.join(self.tmp, "SM WoT Assistant")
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
        base = f"http://127.0.0.1:{self.port}"
        for _ in range(60):
            time.sleep(0.5)
            if self.proc.poll() is not None:
                return False
            try:
                _http("GET", base + "/api/paint/state", timeout=3)
                return True
            except (urllib.error.URLError, OSError, ValueError):
                continue
        return False

    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def settle_state(self, tries: int = 30):
        seen, cnt, stable = None, None, 0
        for _ in range(tries):
            time.sleep(0.5)
            try:
                code, s = _http("GET", self.base() + "/api/paint/state", timeout=3)
            except (urllib.error.URLError, OSError, ValueError):
                continue
            if code != 200 or not isinstance(s, dict):
                continue
            m = s.get("map_id")
            c = len(s["elements"]["local"]) + len(s["elements"]["group"])
            if m == seen and c == cnt:
                stable += 1
                if stable >= 3:
                    return s
            else:
                stable, seen, cnt = 0, m, c
        return None

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID",
                                str(self.proc.pid)],
                               capture_output=True, timeout=30)
                self.proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                try:
                    self.proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        shutil.rmtree(self.tmp, ignore_errors=True)


def section_live_http() -> None:
    print("\n== 1. LIVE HTTP (export / import) ==")
    if _mutex_busy():
        check("mutex free", False, "real app is running")
        return
    check("mutex free", True)

    real_dir = os.path.join(os.environ.get("APPDATA", ""), "SM WoT Assistant")
    sha_before = {}
    for fn in ("saved_schemes.json", "map_drawings.json"):
        p = os.path.join(real_dir, fn)
        if os.path.isfile(p):
            sha_before[fn] = _sha(p)

    app = AppRun("sm_wot_5b_", PORT)
    try:
        if not app.start():
            check("bridge ready", False)
            return
        check("bridge ready", True)
        state = app.settle_state()
        check("state settled", state is not None,
              str(state and state.get("map_id")))
        if state is None:
            return
        base = app.base()
        map_id = state["map_id"]
        dr_path = os.path.join(app.ud, "map_drawings.json")

        # --- exports match live state -------------------------------------
        code, cur = _http("GET", base + f"/api/tactics/export_current?map_id={map_id}")
        check("export_current: 200", code == 200, str(code))
        cur = cur or {}
        check("export_current: filename ends .json",
              str(cur.get("filename", "")).endswith(".json"),
              str(cur.get("filename")))
        data = cur.get("data") or {}
        check("export_current: map_id matches", data.get("map_id") == map_id)
        live_local = state["elements"]["local"]
        check("export_current: drawings == live elements",
              data.get("drawings") == live_local,
              f"{len(data.get('drawings') or [])} vs {len(live_local)}")

        code, allr = _http("GET", base + "/api/tactics/export_all")
        check("export_all: 200", code == 200, str(code))
        allr = allr or {}
        alld = allr.get("data") or {}
        check("export_all: type all_maps", alld.get("type") == "all_maps")
        dw = alld.get("drawings") or {}
        check("export_all: current map present", map_id in dw)
        check("export_all: total_maps == len(drawings)",
              alld.get("total_maps") == len(dw),
              f"{alld.get('total_maps')} vs {len(dw)}")
        check("export_all: map_names cover drawings",
              set((alld.get("map_names") or {}).keys()) == set(dw.keys()))
        check("export_all: filename all_maps.json",
              allr.get("filename") == "all_maps.json",
              str(allr.get("filename")))

        n_before = len(_dial(dr_path)) if os.path.isfile(dr_path) else 0

        # --- all-maps import: preview -> replace ---------------------------
        src_all = {"m1": [_element(0.1)], "m2": [_element(0.2), _element(0.3)]}
        content = json.dumps({"type": "all_maps", "drawings": src_all})
        code, pv = _http("POST", base + "/api/tactics/import",
                         {"content": content})
        check("import preview: 200", code == 200, str(code))
        prev = (pv or {}).get("import_preview") or {}
        check("import preview: kind all", prev.get("kind") == "all",
              str(prev))
        check("import preview: src_maps 2", prev.get("src_maps") == 2,
              str(prev.get("src_maps")))
        time.sleep(0.5)
        n_after_preview = len(_dial(dr_path)) if os.path.isfile(dr_path) else 0
        check("import preview: files untouched",
              n_after_preview == n_before,
              f"{n_after_preview} vs {n_before}")

        code, rep = _http("POST", base + "/api/tactics/import",
                          {"content": content, "decision": "replace"})
        check("import replace: ok", (rep or {}).get("import_ok") is True,
              str(rep and rep.get("import_error")))
        res = (rep or {}).get("import_result") or {}
        check("import replace: result counts",
              res.get("kind") == "all" and res.get("src_maps") == 2
              and res.get("total") == 3, str(res))
        time.sleep(0.6)
        db = _dial(dr_path)
        check("import replace: file == source", db == src_all,
              f"keys={sorted(db)}")
        code, st2 = _http("GET", base + "/api/paint/state")
        check("import replace: current map emptied",
              len(st2["elements"]["local"]) == 0,
              str(len(st2["elements"]["local"])))

        # --- merge (same source again -> doubles items) --------------------
        code, mrg = _http("POST", base + "/api/tactics/import",
                          {"content": content, "decision": "merge"})
        check("import merge: ok", (mrg or {}).get("import_ok") is True)
        mres = (mrg or {}).get("import_result") or {}
        check("import merge: total = 6", mres.get("total") == 6,
              str(mres))
        time.sleep(0.6)
        db = _dial(dr_path)
        check("import merge: m1 extended",
              len(db.get("m1") or []) == 2, str(len(db.get("m1") or [])))

        # --- single-map import into the current map -----------------------
        single = {"map_id": map_id, "map_name": "E2E MAP",
                  "drawings": [_element(0.6), _element(0.7)]}
        code, spv = _http("POST", base + "/api/tactics/import",
                          {"content": json.dumps(single)})
        sprev = (spv or {}).get("import_preview") or {}
        check("single preview: kind single + items",
              sprev.get("kind") == "single" and sprev.get("items") == 2,
              str(sprev))
        check("single preview: no mismatch",
              sprev.get("mismatch") is False, str(sprev.get("mismatch")))
        code, simp = _http("POST", base + "/api/tactics/import",
                           {"content": json.dumps(single), "decision": "merge"})
        check("single merge: ok", (simp or {}).get("import_ok") is True)
        sres = (simp or {}).get("import_result") or {}
        check("single merge: items 2",
              sres.get("kind") == "single" and sres.get("items") == 2,
              str(sres))
        code, st3 = _http("GET", base + "/api/paint/state")
        check("single merge: canvas has 2 elements",
              len(st3["elements"]["local"]) == 2,
              str(len(st3["elements"]["local"])))

        # --- mismatch warning ---------------------------------------------
        other = {"map_id": "99_other", "map_name": "Other",
                 "drawings": [_element(0.9)]}
        code, mpv = _http("POST", base + "/api/tactics/import",
                          {"content": json.dumps(other)})
        mprev = (mpv or {}).get("import_preview") or {}
        check("mismatch flagged", mprev.get("mismatch") is True,
              str(mprev))

        # --- cancel / invalid ---------------------------------------------
        # дочекатися debounced-запису попереднього merge (250 мс таймер)
        time.sleep(1.0)
        before_cancel = _dial(dr_path)
        code, cnc = _http("POST", base + "/api/tactics/import",
                          {"content": content, "decision": "cancel"})
        check("cancel: cancelled flag", (cnc or {}).get("import_cancelled") is True)
        time.sleep(0.8)
        check("cancel: files untouched", _dial(dr_path) == before_cancel)

        code, bad = _http("POST", base + "/api/tactics/import",
                          {"content": "{not json"})
        check("invalid JSON rejected", (bad or {}).get("import_ok") is False
              and bool((bad or {}).get("import_error")),
              str(bad and bad.get("import_error")))
        code, bad2 = _http("POST", base + "/api/tactics/import",
                          {"content": json.dumps({"drawings": "x"})})
        check("invalid structure rejected",
              (bad2 or {}).get("import_ok") is False
              and bool((bad2 or {}).get("import_error")),
              str(bad2 and bad2.get("import_error")))
        code, empty = _http("POST", base + "/api/tactics/import", {"content": ""})
        check("empty content rejected", (empty or {}).get("import_ok") is False)

        code, missing = _http("GET", base + "/api/tactics/export_current?map_id=nosuch")
        check("export_current: unknown map -> 404", code == 404, str(code))

        for fn, sha in sha_before.items():
            p = os.path.join(real_dir, fn)
            check(f"D3: real {fn} unchanged",
                  os.path.isfile(p) and _sha(p) == sha)
    finally:
        app.stop()


# =========================================================================
# 2. LIVE JS UI — real page drives import/export
# =========================================================================
JS_UI_RUNNER = r'''
import json, sys, time
import webview

url = sys.argv[1]
result = {}

KICK = r"""
window.__e2e_ie = { done: false, steps: [] };
(async function () {
  var S = window.__e2e_ie;
  function log(k, v) { S.steps.push([k, v]); }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function el(id) { return document.getElementById(id); }
  function modalOpen() { var w = el("modalWrap"); return !!w && !w.hidden; }
  function status() { return el("palStatus").textContent; }
  async function state() {
    var r = await fetch("/api/paint/state");
    return await r.json();
  }
  try {
    /* чекаємо кінець Tk-splash (SSE view) */
    try {
      var esv = new EventSource("/events");
      esv.addEventListener("view", function () { S.view_seen = true; });
    } catch (e) {}
    for (var vw = 0; vw < 120 && !S.view_seen; vw++) { await sleep(500); }
    await sleep(1200);
    log("view_seen", !!S.view_seen);

    var st = await state();
    var mapId = st.map_id;
    var count0 = (st.elements.local || []).length;

    /* Import: підкладаємо File у прихований input (DataTransfer) */
    var single = {
      map_id: mapId, map_name: "E2E UI MAP",
      drawings: [{
        type: "marker", coords: [0.55, 0.55, 0.6, 0.6],
        color: "#00ff00", thickness: 3, scale: 1.0, norm: "img",
        modes: [], classes: [], text: "",
      }],
    };
    var imp = el("impFile");
    var dt = new DataTransfer();
    dt.items.add(new File([JSON.stringify(single)], "e2e_import.json",
                          { type: "application/json" }));
    imp.files = dt.files;
    imp.dispatchEvent(new Event("change"));

    var opened = false;
    for (var i = 0; i < 50; i++) {
      if (modalOpen()) { opened = true; break; }
      await sleep(100);
    }
    log("import_modal_opened", opened);
    log("import_modal_hint", (document.querySelector("#mBody .mhint") || {}).textContent || "");
    log("import_modal_buttons",
        Array.prototype.map.call(
          document.querySelectorAll("#mFoot button"),
          function (b) { return b.textContent; }));

    var mergeBtn = null;
    Array.prototype.forEach.call(
      document.querySelectorAll("#mFoot button"),
      function (b) { if (b.textContent === "Merge") mergeBtn = b; });
    if (mergeBtn) mergeBtn.click();
    await sleep(1800);
    var st2 = await state();
    log("after_merge_count", (st2.elements.local || []).length);
    log("count_before", count0);
    log("after_merge_status", status());

    /* Export current */
    el("btnExport").click();
    await sleep(1500);
    log("export_status", status());

    /* Export all */
    el("btnExportAll").click();
    await sleep(1500);
    log("export_all_status", status());

    S.done = true;
  } catch (e) {
    S.err = String(e);
    S.done = true;
  }
})();
"""

POLL = "JSON.stringify(window.__e2e_ie && window.__e2e_ie.%s)"


def poll(win, name, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        raw = win.evaluate_js(POLL % name)
        if isinstance(raw, str) and raw and raw != "null":
            try:
                v = json.loads(raw)
                if v is not None:
                    return v
            except Exception:  # noqa: BLE001
                pass
        time.sleep(0.25)
    return None


def run():
    global result
    time.sleep(3.0)
    try:
        win.evaluate_js(KICK)
        deadline = time.time() + 120
        while time.time() < deadline:
            if poll(win, "done", timeout=2) is True:
                break
        result["steps"] = poll(win, "steps", timeout=5) or []
        result["err"] = poll(win, "err", timeout=1)
    except Exception as e:  # noqa: BLE001
        result["runner_err"] = repr(e)
    time.sleep(0.2)
    win.destroy()


win = webview.create_window("SM WoT Assistant \u2014 5b", url,
                            width=1280, height=860)
webview.start(run)
print("JS_RESULT:" + json.dumps(result, ensure_ascii=False))
'''


def section_live_js_ui() -> None:
    print("\n== 2. LIVE JS UI (import / export on the real page) ==")
    if _mutex_busy():
        check("JS UI: mutex free", False, "real app running")
        return
    check("JS UI: mutex free", True)

    real_dir = os.path.join(os.environ.get("APPDATA", ""), "SM WoT Assistant")
    sha_before = {}
    for fn in ("saved_schemes.json", "map_drawings.json"):
        p = os.path.join(real_dir, fn)
        if os.path.isfile(p):
            sha_before[fn] = _sha(p)

    app = AppRun("sm_wot_5bjs_", PORT + 2)
    js_tmp = os.path.join(tempfile.gettempdir(), "sm_wot_5b_js.py")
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
            errors="replace", timeout=180, cwd=ROOT,
        )
        out = (shell.stdout or "") + (shell.stderr or "")
        line = next((ln for ln in out.splitlines()
                     if ln.startswith("JS_RESULT:")), None)
        check("JS UI: shell ran the page E2E", line is not None, out[-500:])
        if not line:
            return
        res = json.loads(line[len("JS_RESULT:"):])
        check("JS UI: no runner error",
              "runner_err" not in res, str(res.get("runner_err")))
        st = {}
        for k, v in res.get("steps") or []:
            st[k] = v
        check("JS UI: no in-page error", not st.get("err"), str(st.get("err")))

        check("JS UI: import modal opened",
              st.get("import_modal_opened") is True)
        hint = st.get("import_modal_hint") or ""
        check("JS UI: preview hint rendered",
              "Replace or merge?" in hint and "Items: 1" in hint, hint[:160])
        check("JS UI: modal has Cancel/Merge/Replace",
              st.get("import_modal_buttons") == ["Cancel", "Merge", "Replace"],
              str(st.get("import_modal_buttons")))
        n0 = st.get("count_before")
        n1 = st.get("after_merge_count")
        check("JS UI: merge added the element",
              isinstance(n0, int) and isinstance(n1, int) and n1 == n0 + 1,
              f"{n0} -> {n1}")
        check("JS UI: import status",
              str(st.get("after_merge_status") or "").startswith("imported "),
              str(st.get("after_merge_status")))
        check("JS UI: export current status",
              str(st.get("export_status") or "").startswith("exported: "),
              str(st.get("export_status")))
        check("JS UI: export all status",
              st.get("export_all_status") == "exported: all_maps.json",
              str(st.get("export_all_status")))

        for fn, sha in sha_before.items():
            p = os.path.join(real_dir, fn)
            check(f"JS UI D3: real {fn} unchanged",
                  os.path.isfile(p) and _sha(p) == sha)
    except subprocess.TimeoutExpired:
        check("JS UI: finished in time", False, "timeout 180s")
    except Exception as e:  # noqa: BLE001
        check("JS UI: ran", False, repr(e))
    finally:
        app.stop()
        if os.path.isfile(js_tmp):
            try:
                os.remove(js_tmp)
            except OSError:
                pass


def main() -> int:
    print("== GATE 5b: tactics import / export ==")
    section_live_http()
    section_live_js_ui()
    passed = sum(1 for _n, ok, _d in RESULTS if ok)
    failed = len(RESULTS) - passed
    print(f"\n== GATE 5b: {passed} PASS, {failed} FAIL ==")
    if failed:
        for name, ok, detail in RESULTS:
            if not ok:
                print(f"  FAILED: {name}  ({detail})")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
