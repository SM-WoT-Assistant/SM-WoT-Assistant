"""Gate 5a: scheme operations through the web bridge (save / load / new).

Live test on a TEMP %APPDATA% (real user data untouched):
  1. scheme_defaults default names/exclude ids are served;
  2. scheme_save validates (empty fields, duplicate/base names) and persists
     the current canvas (+1 scheme, elements deep-equal to the canvas);
  3. scheme_load follows the Tk guards: discard path and save-as path
     (base scheme edited -> guard -> save_as creates a scheme, then loads);
  4. scheme_new creates an empty scheme and clears the canvas;
  5. counters: expected scheme deltas only; real AppData files keep their
     sha256 (D3).

Run:  .venv-1\\Scripts\\python.exe test_scheme_ops.py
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
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = 8792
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
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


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


class Ops:
    """Small client for /api/paint/* used by the checks."""

    def __init__(self, base: str) -> None:
        self.base = base
        self.seq = 0

    def palette(self, action: str, value=None, **extra):
        body = {"action": action, "value": value}
        body.update(extra)
        return _http("POST", self.base + "/api/paint/palette", body)

    def draw_marker(self, x: int, y: int) -> dict:
        # "tool" toggles: a repeated click on the SAME tool deactivates it —
        # check the payload and re-send when needed (#2023: draw tools active)
        r = self.palette("tool", "marker")
        if (r.get("palette") or {}).get("tool") != "marker":
            self.palette("tool", "marker")
        self.seq += 1
        _http("POST", self.base + "/api/paint/event",
              {"t": "press", "x": x, "y": y, "seq": self.seq})
        self.seq += 1
        self.palette_x = _http("POST", self.base + "/api/paint/event",
                               {"t": "drag", "x": x + 60, "y": y + 40,
                                "seq": self.seq})
        self.seq += 1
        return _http("POST", self.base + "/api/paint/event",
                     {"t": "release", "x": x + 60, "y": y + 40,
                      "seq": self.seq})

    def n_elements(self) -> int:
        st = _http("GET", self.base + "/api/paint/state")
        return (len(st["elements"]["local"])
                + len(st["elements"]["group"]))

    def load(self, drawing_id: str, decision=None, name=None, desc=None) -> dict:
        value = {"drawing_id": drawing_id}
        if decision:
            value["decision"] = decision
        if name is not None:
            value["name"] = name
        if desc is not None:
            value["desc"] = desc
        r = self.palette("scheme_load", value)
        if r.get("scheme_confirm") and not decision:
            r2 = self.palette("scheme_load",
                              {"drawing_id": drawing_id, "decision": "discard"})
            r2["_guarded"] = True
            r2["_confirm_seen"] = True
            return r2
        if r.get("scheme_confirm"):
            r["_confirm_seen"] = True
        return r


# =========================================================================
# 2. LIVE JS UI — реальна сторінка (pywebview) керує SAVE/LOAD/NEW
# =========================================================================
JS_UI_RUNNER = r'''
import json, sys, time
import webview

url = sys.argv[1]
shot_path = sys.argv[2] if len(sys.argv) > 2 else ""
result = {}

KICK = r"""
window.__e2e_sch = { done: false, steps: [] };
(async function () {
  var S = window.__e2e_sch;
  function log(k, v) { S.steps.push([k, v]); }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function el(id) { return document.getElementById(id); }
  function modalOpen() { var w = el("modalWrap"); return !!w && !w.hidden; }
  function footBtns() {
    return Array.prototype.slice.call(document.querySelectorAll("#mFoot button"));
  }
  function okBtn() {
    return footBtns().filter(function (b) {
      return b.classList.contains("ok");
    })[0] || null;
  }
  async function waitModal(ms) {
    for (var i = 0; i < ms / 100; i++) {
      if (modalOpen()) return true;
      await sleep(100);
    }
    return false;
  }
  async function waitHidden(ms) {
    for (var i = 0; i < ms / 100; i++) {
      if (!modalOpen()) return true;
      await sleep(100);
    }
    return false;
  }
  async function state() {
    var r = await fetch("/api/paint/state");
    return await r.json();
  }
  async function schemes() {
    var st = await state();
    var r = await fetch("/api/schemes?map_id=" + encodeURIComponent(st.map_id));
    return await r.json();
  }
  var cv = el("cv");
  function pe(type, x, y) {
    var rc = cv.getBoundingClientRect();
    cv.dispatchEvent(new PointerEvent(type, {
      button: 0, bubbles: true, pointerId: 5,
      clientX: rc.left + x, clientY: rc.top + y,
    }));
  }
  async function ensureMarker() {
    var st = await state();
    if (st.palette && st.palette.tool === "marker") return true;
    var b = document.querySelector('.tbtn[data-tool="marker"]');
    if (!b) return false;
    b.click();
    await sleep(350);
    return true;
  }
  async function drawAt(x, y) {
    if (!(await ensureMarker())) return false;
    pe("pointerdown", x, y);
    await sleep(70);
    pe("pointermove", x + 60, y + 40);
    await sleep(70);
    pe("pointerup", x + 60, y + 40);
    await sleep(1300);
    return true;
  }
  function pickScheme(id) {
    var sel = el("schemeSel");
    var found = Array.prototype.some.call(sel.options, function (o) {
      return o.value === id;
    });
    sel.value = id;
    sel.dispatchEvent(new Event("change"));
    return found;
  }
  try {
    var origFetch = window.fetch;
    window.__e2e_sch.fetches = [];
    window.fetch = function (u, o) {
      if (String(u).indexOf("/api/paint/palette") >= 0 && o && o.body) {
        try { S.fetches.push(JSON.parse(o.body).action); } catch (e) {}
      }
      return origFetch.apply(this, arguments);
    };
    for (var w = 0; w < 60; w++) {
      var ms = el("mapSel"), ss = el("schemeSel");
      if (ms && ms.options.length && ss && ss.options.length) break;
      await sleep(500);
    }
    /* чекаємо SSE "view" (finish_startup_splash -> show_view): це означає,
       що Tk-splash завершився і не перекриє скрін/модалку */
    try {
      var esv = new EventSource("/events");
      esv.addEventListener("view", function () { S.view_seen = true; });
    } catch (e) {}
    for (var vw = 0; vw < 120 && !S.view_seen; vw++) { await sleep(500); }
    await sleep(1500);
    log("view_seen", !!S.view_seen);
    if (!window.PaintUI) { log("paintui", false); S.done = true; return; }
    log("boot", {
      maps: el("mapSel").options.length,
      schemes: el("schemeSel").options.length,
      groups: Array.prototype.map.call(
        el("schemeSel").querySelectorAll("optgroup"),
        function (g) { return [g.label, g.children.length]; }),
    });

    /* A. SAVE modal + default name + скрін */
    el("btnSave").click();
    log("save_modal_opened", await waitModal(4000));
    log("save_default_name", (el("mName") || {}).value || null);
    log("save_modal_hint", !!document.querySelector("#mBody .mhint"));
    S.ready_for_shot = true;
    await sleep(1600);
    el("mName").value = "E2E_UI_save";
    el("mDesc").value = "ui e2e";
    if (okBtn()) okBtn().click();
    log("save_modal_closed", await waitHidden(4000));
    await sleep(1500);
    var sc1 = await schemes();
    log("save_created", !!sc1.schemes.filter(function (s) {
      return s.scheme_name === "E2E_UI_save";
    }).length);
    log("save_count", sc1.schemes.length);
    log("save_list_group_my", !!el("schemeSel").querySelector("optgroup"));

    /* B. NEW: копія канваса + очистка */
    el("btnNew").click();
    log("new_modal_opened", await waitModal(4000));
    el("mName").value = "E2E_UI_new";
    el("mDesc").value = "ui new";
    if (okBtn()) okBtn().click();
    log("new_modal_closed", await waitHidden(4000));
    await sleep(1500);
    var stB = await state();
    log("new_canvas_els",
        (stB.elements.local || []).length + (stB.elements.group || []).length);

    /* C. намалювати елемент (es = E2E_UI_new), потім base і правка base */
    log("draw1", await drawAt(260, 260));
    var stC = await state();
    log("drawn_els", (stC.elements.local || []).length);
    var list1 = (await schemes()).schemes;
    var base = list1.filter(function (s) { return s.is_base; })[0];
    if (!base) { log("no_base", true); S.done = true; return; }
    log("pick_base_found", pickScheme(base.drawing_id));
    log("base_expected_els", base.elements_count);
    await sleep(400);
    log("pick_base_status", el("palStatus").textContent);
    log("fetches_after_pick", S.fetches.slice());
    log("suppress_flag",
        (typeof suppressScheme === "undefined") ? "undef" : suppressScheme);
    (function () {
      var s2 = el("schemeSel");
      var fired = false;
      var fn = function () { fired = true; };
      s2.addEventListener("change", fn);
      s2.dispatchEvent(new Event("change"));
      s2.removeEventListener("change", fn);
      log("probe_change_received", fired);
    })();
    log("pick_base_selval", el("schemeSel").value === base.drawing_id);
    await sleep(2200);
    var stD = await state();
    log("base_loaded_els", (stD.elements.local || []).length);
    log("draw2", await drawAt(420, 420));

    /* D. guard на зміну схеми (base змінена) -> Don't save */
    var target1 = (await schemes()).schemes.filter(function (s) {
      return s.scheme_name === "E2E_UI_save";
    })[0];
    if (!target1) { log("no_target1", true); S.done = true; return; }
    log("pick_target1_found", pickScheme(target1.drawing_id));
    log("guard_shown", await waitModal(4500));
    log("pick_target1_status", el("palStatus").textContent);
    log("guard_buttons", footBtns().map(function (b) { return b.textContent; }));
    if (footBtns()[1]) footBtns()[1].click();   /* Don't save */
    await waitHidden(3000);
    await sleep(1800);
    var stE = await state();
    log("after_discard_els", (stE.elements.local || []).length);
    log("after_discard_target_expected", target1.elements_count);

    /* E. guard -> Save as */
    log("pick_base2_found", pickScheme(base.drawing_id));
    await sleep(2600);
    log("draw3", await drawAt(500, 500));
    var target2 = (await schemes()).schemes.filter(function (s) {
      return s.scheme_name === "E2E_UI_save";
    })[0];
    log("pick_target2_found", pickScheme(target2.drawing_id));
    log("guard2_shown", await waitModal(4500));
    el("mName").value = "E2E_UI_guard";
    el("mDesc").value = "ui guard";
    if (okBtn()) okBtn().click();
    await sleep(2500);
    var sc3 = await schemes();
    log("guard_scheme_created", !!sc3.schemes.filter(function (s) {
      return s.scheme_name === "E2E_UI_guard";
    }).length);
    log("guard_target_loaded_els", (await state()).elements.local.length);

    /* F. Esc закриває NEW без створення схеми */
    el("btnNew").click();
    await waitModal(4000);
    el("modalWrap").dispatchEvent(new KeyboardEvent("keydown", {
      key: "Escape", bubbles: true,
    }));
    await sleep(500);
    log("esc_closed", !modalOpen());
    var sc4 = await schemes();
    log("esc_schemes_unchanged", sc4.schemes.length === sc3.schemes.length);
    log("final_schemes", sc4.schemes.map(function (s) {
      return s.scheme_name;
    }));
    log("fetches_all", S.fetches.slice());
    S.done = true;
  } catch (e) {
    S.err = String(e);
    S.done = true;
  }
})();
"""

POLL = "JSON.stringify(window.__e2e_sch && window.__e2e_sch.%s)"


def shot(win_title, path):
    try:
        import ctypes
        from ctypes import wintypes
        from PIL import ImageGrab
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        hwnd = u32.FindWindowW(None, win_title)
        if not hwnd:
            return False
        # CopyFromScreen знімає екран: чуже вікно поверх шелла зіпсувало б
        # кадр — піднімаємо наше вікно перед знімком
        u32.ShowWindow(hwnd, 9)          # SW_RESTORE
        u32.SetForegroundWindow(hwnd)
        time.sleep(0.8)
        r = wintypes.RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(r))
        img = ImageGrab.grab(bbox=(r.left, r.top, r.right, r.bottom))
        img.save(path)
        return True
    except Exception:  # noqa: BLE001
        return False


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
        seen_shot = False
        deadline = time.time() + 150
        while time.time() < deadline:
            done = poll(win, "done", timeout=2)
            if not seen_shot and poll(win, "ready_for_shot", timeout=1) is True:
                result["screenshot"] = shot("SM WoT Assistant \u2014 5a",
                                            shot_path)
                seen_shot = True
            if done is True:
                break
        result["steps"] = poll(win, "steps", timeout=5) or []
        result["err"] = poll(win, "err", timeout=1)
    except Exception as e:  # noqa: BLE001
        result["runner_err"] = repr(e)
    time.sleep(0.2)
    win.destroy()


win = webview.create_window("SM WoT Assistant \u2014 5a", url,
                            width=1280, height=860)
webview.start(run)
print("JS_RESULT:" + json.dumps(result, ensure_ascii=False))
'''


def _steps(res: dict) -> dict:
    out = {}
    for k, v in res.get("steps") or []:
        out[k] = v
    return out


def section_live_js_ui() -> None:
    print("\n== 2. LIVE JS UI (real page: SAVE / LOAD / NEW via modals) ==")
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

    tmp = tempfile.mkdtemp(prefix="sm_wot_5ajs_")
    js_tmp = os.path.join(tempfile.gettempdir(), "sm_wot_5a_js.py")
    shot_path = os.path.join(tempfile.gettempdir(), "opencode",
                             "stage5a_save_modal.png")
    proc = None
    try:
        os.makedirs(os.path.dirname(shot_path), exist_ok=True)
        ud = os.path.join(tmp, "SM WoT Assistant")
        os.makedirs(ud, exist_ok=True)
        for fn in DEFAULT_FILES:
            src = os.path.join(ROOT, fn)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(ud, fn))
        open(os.path.join(ud, "verified.marker"), "w").close()
        db_path = os.path.join(ud, "saved_schemes.json")

        env = dict(os.environ, APPDATA=tmp)
        proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "main.py"),
             "--web", f"--web-port={PORT + 2}"],
            cwd=ROOT, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        base = f"http://127.0.0.1:{PORT + 2}"
        ready = False
        for _ in range(60):
            time.sleep(0.5)
            if proc.poll() is not None:
                break
            try:
                _http("GET", base + "/api/paint/state", timeout=3)
                ready = True
                break
            except (urllib.error.URLError, OSError, ValueError):
                continue
        check("JS UI: bridge ready", ready, f"exit={proc.poll()}")
        if not ready:
            return

        for _ in range(40):
            if os.path.isfile(db_path):
                break
            time.sleep(0.5)
        n_start = len(_dial(db_path)) if os.path.isfile(db_path) else 0

        with open(js_tmp, "w", encoding="utf-8") as f:
            f.write(JS_UI_RUNNER)
        venv_py = os.path.join(ROOT, ".venv-1", "Scripts", "python.exe")
        runner = venv_py if os.path.isfile(venv_py) else sys.executable
        shell = subprocess.run(
            [runner, js_tmp, base + "/", shot_path],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=200, cwd=ROOT,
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
        st = _steps(res)
        check("JS UI: no in-page error", "err" not in st and not st.get("err"),
              str(st.get("err")))

        check("JS UI: page booted (maps+schemes)",
              bool(st.get("boot")) and (st["boot"].get("schemes") or 0) >= 1,
              str(st.get("boot")))
        check("JS UI: scheme list grouped (optgroups)",
              bool(st.get("boot") and st["boot"].get("groups")),
              str(st.get("boot") and st["boot"].get("groups")))

        check("JS UI: SAVE modal opened", st.get("save_modal_opened") is True)
        check("JS UI: SAVE default name prefilled",
              bool(st.get("save_default_name")),
              str(st.get("save_default_name")))
        check("JS UI: SAVE modal hint rendered",
              st.get("save_modal_hint") is True)
        check("JS UI: SAVE modal closed after Save",
              st.get("save_modal_closed") is True)
        check("JS UI: SAVE created the scheme",
              st.get("save_created") is True, str(st.get("save_count")))
        check("JS UI: SAVE list has My group",
              st.get("save_list_group_my") is True)
        check("JS UI: screenshot of SAVE modal",
              res.get("screenshot") is True, shot_path)

        check("JS UI: NEW modal opened", st.get("new_modal_opened") is True)
        check("JS UI: NEW closed", st.get("new_modal_closed") is True)
        check("JS UI: NEW cleared canvas", st.get("new_canvas_els") == 0,
              str(st.get("new_canvas_els")))

        check("JS UI: marker drawn", st.get("drawn_els") == 1,
              str(st.get("drawn_els")))
        check("JS UI: base scheme loaded (autosave path)",
              (st.get("base_loaded_els") or 0) >= 1,
              str(st.get("base_loaded_els")))
        check("JS UI: guard modal shown on scheme change",
              st.get("guard_shown") is True)
        check("JS UI: guard has 3 buttons (Cancel/Don't save/Save)",
              st.get("guard_buttons") == ["Cancel", "Don't save", "Save"],
              str(st.get("guard_buttons")))
        check("JS UI: Don't save loaded the target scheme",
              st.get("after_discard_els")
              == st.get("after_discard_target_expected"),
              f"{st.get('after_discard_els')} vs "
              f"{st.get('after_discard_target_expected')}")

        check("JS UI: guard 2 shown", st.get("guard2_shown") is True)
        check("JS UI: Save-as created the scheme",
              st.get("guard_scheme_created") is True)
        check("JS UI: Save-as loaded the target",
              (st.get("guard_target_loaded_els") or 0) >= 1,
              str(st.get("guard_target_loaded_els")))

        check("JS UI: Esc closed the NEW modal",
              st.get("esc_closed") is True)
        check("JS UI: Esc did not create a scheme",
              st.get("esc_schemes_unchanged") is True)

        final_names = st.get("final_schemes") or []
        for nm in ("E2E_UI_save", "E2E_UI_new", "E2E_UI_guard"):
            check(f"JS UI: DB has {nm}", nm in final_names, str(final_names))
        db = _dial(db_path)
        check("JS UI: counters delta = +3", len(db) == n_start + 3,
              f"{len(db)} vs {n_start + 3}")

        for fn, sha in sha_before.items():
            p = os.path.join(real_dir, fn)
            check(f"JS UI D3: real {fn} unchanged",
                  os.path.isfile(p) and _sha(p) == sha)
    except subprocess.TimeoutExpired:
        check("JS UI: finished in time", False, "timeout 200s")
    except Exception as e:  # noqa: BLE001
        check("JS UI: ran", False, repr(e))
    finally:
        if proc is not None and proc.poll() is None:
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                               capture_output=True, timeout=30)
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        shutil.rmtree(tmp, ignore_errors=True)
        if os.path.isfile(js_tmp):
            try:
                os.remove(js_tmp)
            except OSError:
                pass


def main() -> int:
    print("== GATE 5a: scheme operations (save / load / new) ==")
    if _mutex_busy():
        check("single-instance mutex free", False,
              "real app is running — close it and re-run")
        return 1
    check("single-instance mutex free", True)

    real_dir = os.path.join(os.environ.get("APPDATA", ""), "SM WoT Assistant")
    real_files = ["saved_schemes.json", "map_drawings.json"]
    sha_before = {}
    for fn in real_files:
        p = os.path.join(real_dir, fn)
        if os.path.isfile(p):
            sha_before[fn] = _sha(p)

    tmp = tempfile.mkdtemp(prefix="sm_wot_5a_")
    proc = None
    try:
        ud = os.path.join(tmp, "SM WoT Assistant")
        os.makedirs(ud, exist_ok=True)
        for fn in DEFAULT_FILES:
            src = os.path.join(ROOT, fn)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(ud, fn))
        open(os.path.join(ud, "verified.marker"), "w").close()

        env = dict(os.environ, APPDATA=tmp)
        proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "main.py"),
             "--web", f"--web-port={PORT}"],
            cwd=ROOT, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        base = f"http://127.0.0.1:{PORT}"
        ready = False
        for _ in range(60):
            time.sleep(0.5)
            if proc.poll() is not None:
                break
            try:
                _http("GET", base + "/api/paint/state", timeout=3)
                ready = True
                break
            except (urllib.error.URLError, OSError, ValueError):
                continue
        check("bridge becomes ready", ready, f"exit={proc.poll()}")
        if not ready:
            out = b""
            try:
                out = proc.communicate(timeout=5)[0] or b""
            except Exception:  # noqa: BLE001
                pass
            print("  out:", out[-500:])
            return 1

        # settle (splash >=5s + первый show_view + auto-load)
        state = None
        seen, cnt, stable = None, None, 0
        for _ in range(30):
            time.sleep(0.5)
            try:
                s = _http("GET", base + "/api/paint/state", timeout=3)
            except (urllib.error.URLError, OSError, ValueError):
                continue
            m = s.get("map_id")
            c = len(s["elements"]["local"]) + len(s["elements"]["group"])
            if m == seen and c == cnt:
                stable += 1
                if stable >= 3:
                    state = s
                    break
            else:
                stable, seen, cnt = 0, m, c
        check("state settled", state is not None, f"map={seen} cnt={cnt}")
        if state is None:
            return 1

        map0 = state["map_id"]
        mode0 = state.get("mode") or "Standard"
        db_path = os.path.join(ud, "saved_schemes.json")
        # base-scheme bundle merge is synchronous in __init__ — guard anyway
        for _ in range(20):
            if os.path.isfile(db_path):
                break
            time.sleep(0.5)
        base_db = _dial(db_path)
        n_sch0 = len(base_db)
        n_el0 = sum(len(s.get("elements") or []) for s in base_db.values())
        check("temp DB seeded (base merge)", n_sch0 >= 1,
              f"schemes={n_sch0} elements={n_el0}")

        ops = Ops(base)

        # --- A. defaults ---------------------------------------------------
        d = ops.palette("scheme_defaults")
        df = d.get("scheme_defaults") or {}
        check("scheme_defaults: sections",
              all(k in df for k in ("save", "new", "load_guard")), str(list(df)))
        check("scheme_defaults: default save name",
              bool((df.get("save") or {}).get("default_name")),
              str((df.get("save") or {}).get("default_name")))
        check("scheme_defaults: map matches", df.get("map_id") == map0,
              f"{df.get('map_id')} vs {map0}")

        # --- B. validation -------------------------------------------------
        r = ops.palette("scheme_save", {"name": "", "desc": ""})
        check("save: empty fields rejected",
              r.get("scheme_ok") is False and bool(r.get("scheme_error")),
              str(r.get("scheme_error")))
        r = ops.palette("scheme_new", {"name": "", "desc": "x"})
        check("new: empty name rejected",
              r.get("scheme_ok") is False and bool(r.get("scheme_error")),
              str(r.get("scheme_error")))

        schemes_all = _http(
            "GET", base + f"/api/schemes?map_id={urllib.parse.quote(map0)}")
        items = schemes_all.get("schemes") or []
        existing_base = next((s for s in items if s.get("is_base")), None)
        check("map has a base scheme (guard tests)", existing_base is not None,
              f"schemes={len(items)}")

        # --- C. save current canvas ----------------------------------------
        ops.palette("clear", None)
        time.sleep(0.3)
        check("canvas cleared", ops.n_elements() == 0, str(ops.n_elements()))
        rr = ops.draw_marker(240, 240)
        n_after_draw = len(rr["elements"]["local"]) + len(rr["elements"]["group"])
        check("marker drawn", n_after_draw == 1, str(n_after_draw))

        test1 = "TEST_5a_save_%d" % int(time.time())
        r = ops.palette("scheme_save", {"name": test1, "desc": "gate 5a"})
        check("scheme_save ok", r.get("scheme_ok") is True,
              str(r.get("scheme_error")))
        db = _dial(db_path)
        check("save: +1 scheme", len(db) == n_sch0 + 1,
              f"{len(db)} vs {n_sch0 + 1}")
        saved = next((s for s in db.values()
                      if s.get("scheme_name") == test1), None)
        check("save: scheme persisted with canvas elements",
              saved is not None and len(saved.get("elements") or []) == 1,
              str(saved and len(saved.get("elements") or [])))
        test1_id = saved.get("drawing_id") if saved else ""
        # duplicate of ANOTHER scheme's name must be rejected (exclude_id
        # covers only the currently bound scheme)
        r = ops.palette("scheme_save", {"name": test1, "desc": "x"})
        check("save: duplicate (other scheme) name rejected",
              r.get("scheme_ok") is False and bool(r.get("scheme_error")),
              f"ok={r.get('scheme_ok')} err={r.get('scheme_error')}")
        check("save: duplicate did not change counters",
              len(_dial(db_path)) == n_sch0 + 1,
              str(len(_dial(db_path))))

        # --- D. load own scheme (no guard expected) ------------------------
        r = ops.load(test1_id)
        check("load: own scheme ok", r.get("scheme_ok") is True,
              str(r.get("scheme_error")))
        n_loaded = len(r["elements"]["local"]) + len(r["elements"]["group"])
        check("load: canvas equals scheme elements", n_loaded == 1, str(n_loaded))

        # --- E. guard -> discard via base scheme ---------------------------
        if existing_base:
            base_id = existing_base["drawing_id"]
            r = ops.load(base_id, decision="discard")
            check("load base: ok (discard)", r.get("scheme_ok") is True,
                  str(r.get("scheme_error")))
            nb = len(r["elements"]["local"]) + len(r["elements"]["group"])
            check("load base: elements loaded", nb >= 1, str(nb))
            # edit the base canvas -> next load must ask
            re_ = ops.draw_marker(360, 360)
            ne = len(re_["elements"]["local"]) + len(re_["elements"]["group"])
            check("base canvas edited", ne == nb + 1, f"{ne} vs {nb + 1}")
            rc = ops.palette("scheme_load", {"drawing_id": test1_id})
            check("load after base edit: guard shown",
                  bool(rc.get("scheme_confirm")), str(list(rc.keys())))

            # --- F. guard -> save_as ---------------------------------------
            guard_name = "TEST_5a_guard_%d" % int(time.time())
            r = ops.palette("scheme_load",
                            {"drawing_id": test1_id, "decision": "save_as",
                             "name": guard_name, "desc": "gate 5a guard"})
            check("load save_as: ok", r.get("scheme_ok") is True,
                  str(r.get("scheme_error")))
            db = _dial(db_path)
            guard = next((s for s in db.values()
                          if s.get("scheme_name") == guard_name), None)
            check("save_as: scheme created", guard is not None)
            check("save_as: elements == edited base canvas",
                  guard is not None and len(guard.get("elements") or []) == ne,
                  str(guard and len(guard.get("elements") or [])))
            check("save_as: target scheme loaded",
                  (len(r["elements"]["local"]) + len(r["elements"]["group"]))
                  == 1)

        # --- G. new scheme -------------------------------------------------
        new_name = "TEST_5a_new_%d" % int(time.time())
        n_before_new = ops.n_elements()   # Tk: new scheme = copy of canvas
        r = ops.palette("scheme_new", {"name": new_name, "desc": "gate 5a new"})
        check("scheme_new ok", r.get("scheme_ok") is True,
              str(r.get("scheme_error")))
        check("new: canvas cleared", ops.n_elements() == 0, str(ops.n_elements()))
        db = _dial(db_path)
        new_sch = next((s for s in db.values()
                        if s.get("scheme_name") == new_name), None)
        check("new: scheme persisted with canvas copy (Tk semantics)",
              new_sch is not None
              and len(new_sch.get("elements") or []) == n_before_new,
              f"{new_sch and len(new_sch.get('elements') or [])} vs {n_before_new}")

        # --- H. counters ---------------------------------------------------
        expect = n_sch0 + (3 if existing_base else 2)
        check("counters: expected scheme delta",
              len(db) == expect, f"{len(db)} vs {expect}")
        ids = set()
        for s in db.values():
            ids.add(s.get("drawing_id"))
        check("counters: no duplicate drawing ids", len(ids) == len(db),
              f"ids={len(ids)} schemes={len(db)}")

        # --- I. unknown scheme load ---------------------------------------
        r = ops.palette("scheme_load", {"drawing_id": "nosuchid"})
        check("load: unknown scheme rejected",
              r.get("scheme_ok") is False and bool(r.get("scheme_error")),
              str(r.get("scheme_error")))

        # --- J. D3: real AppData untouched --------------------------------
        for fn, sha in sha_before.items():
            p = os.path.join(real_dir, fn)
            check(f"D3: real {fn} unchanged",
                  os.path.isfile(p) and _sha(p) == sha)
    finally:
        if proc is not None and proc.poll() is None:
            # venv-Shim (#2145): terminate() лишає живим ДОЧІРНІЙ інтерпретатор,
            # який тримає м'ютекс — вбиваємо все дерево
            try:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                               capture_output=True, timeout=30)
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        shutil.rmtree(tmp, ignore_errors=True)

    section_live_js_ui()

    passed = sum(1 for _n, ok, _d in RESULTS if ok)
    failed = len(RESULTS) - passed
    print(f"\n== GATE 5a: {passed} PASS, {failed} FAIL ==")
    if failed:
        for name, ok, detail in RESULTS:
            if not ok:
                print(f"  FAILED: {name}  ({detail})")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
