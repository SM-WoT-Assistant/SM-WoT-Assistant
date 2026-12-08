"""Gate 5e: base schemes (make/remove/delete) + groups (select/create/
join/manage/token) + linked schemes through the web bridge.

Sections:
  0. STATIC: AST (web_bridge/main/painting_palette) + node --check (app.js).
  1. LIVE HTTP (temp APPDATA): /api/groups state, select public/unknown,
     identity guards (403 register_first) for all mutating group actions,
     palette `linked` key, base_info + make/remove/delete round-trip on a
     FRESH scheme (created via scheme_save — never a real user scheme).
     Temp APPDATA has no admin_creds.json → RTDB base publish/delete is
     skipped server-side (printed), so the round-trip is local-only; real
     files keep their sha256 (D3).
  2. LIVE JS UI (pywebview shell): group selector has Public + is selected,
     token button hidden on Public, Base section info/buttons reflect
     base_info (incl. admin gating), delete-confirm modal cancel, Create/
     Join client-side validation errors, Manage -> status "group:" without
     a modal (register_first), linked list rendered.

Run:  .venv-1\\Scripts\\python.exe test_stage5e.py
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
PORT = 8811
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
    def __init__(self, prefix: str, port: int,
                 admin_file: bool = False) -> None:
        self.tmp = tempfile.mkdtemp(prefix=prefix)
        self.ud = os.path.join(self.tmp, "SM WoT Assistant")
        self.port = port
        self.proc = None
        self.admin_file = admin_file

    def start(self) -> bool:
        os.makedirs(self.ud, exist_ok=True)
        for fn in DEFAULT_FILES:
            src = os.path.join(ROOT, fn)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(self.ud, fn))
        open(os.path.join(self.ud, "verified.marker"), "w").close()
        if self.admin_file:
            # _detect_admin_installed детектить admin за наявністю
            # admin_settings.json у USER_DATA_DIR — створюємо у temp,
            # щоб HTTP-секція гейту пройшла admin-гілку (is_base flip).
            with open(os.path.join(self.ud, "admin_settings.json"),
                      "w", encoding="utf-8") as f:
                f.write("{}")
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

    def settle_state(self, tries: int = 30):
        seen, cnt, stable = None, None, 0
        for _ in range(tries):
            time.sleep(0.5)
            try:
                code, s = _http("GET", self.base() + "/api/paint/state",
                                timeout=3)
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


# ==========================================================================
# Section 0 — static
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
         os.path.join(ROOT, "painting_palette.py")],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=60, cwd=ROOT,
    )
    check("static: AST 3 files", r.returncode == 0 and "AST OK" in r.stdout,
          (r.stdout + r.stderr)[-300:])
    for js in ("app.js", "paint.js", "mapview.js"):
        r = subprocess.run(["node", "--check",
                            os.path.join(ROOT, "web_ui", "js", js)],
                           capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           timeout=60, cwd=ROOT)
        check(f"static: node --check {js}", r.returncode == 0,
              (r.stdout + r.stderr)[-300:])


# ==========================================================================
# Section 1 — live HTTP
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

    app = AppRun("sm_wot_5ehttp_", PORT, admin_file=True)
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

        # --- /api/groups state ------------------------------------------
        code, g = _http("GET", b + "/api/groups")
        check("groups GET 200", code == 200, str(code))
        check("groups active_id=public",
              isinstance(g, dict) and g.get("active_id") == "public", str(g))
        gl = (g or {}).get("groups") or []
        check("groups list has Public",
              any(x.get("id") == "public" for x in gl
                  if isinstance(x, dict)), str(gl))
        check("groups list labels non-empty",
              all(isinstance(x, dict) and x.get("label")
                  for x in gl), str(gl))
        check("groups token null on public",
              isinstance(g, dict) and g.get("token") is None, str(g))
        check("groups registered flag present",
              isinstance(g, dict) and "registered" in g, str(g))

        # --- select ------------------------------------------------------
        code, r = _http("POST", b + "/api/groups",
                        {"action": "select", "group_id": "public"})
        check("select public 200", code == 200 and (r or {}).get("group_ok"),
              f"{code} {r}")
        check("select payload has elements",
              isinstance(r, dict) and "elements" in r, str(r)[:200])
        check("select payload has linked",
              isinstance(r, dict) and isinstance(r.get("linked"), list),
              str(type((r or {}).get("linked"))))
        code, r = _http("POST", b + "/api/groups",
                        {"action": "select", "group_id": "no_such_group"})
        check("select unknown 404",
              code == 404 and (r or {}).get("group_error") == "unknown_group",
              f"{code} {r}")

        # --- identity guards (temp APPDATA has no identity.json) --------
        for act, extra in (("create", {"name": "xx"}),
                           ("join", {"code": "ABC123"}),
                           ("manage_info", {}),
                           ("kick", {"member_id": "u1"}),
                           ("delete_group", {}),
                           ("delete_scheme", {"drawing_id": "x"}),
                           ("token", {})):
            body = {"action": act}
            body.update(extra)
            code, r = _http("POST", b + "/api/groups", body)
            check(f"guard {act} -> 403 register_first",
                  code == 403
                  and (r or {}).get("group_error") == "register_first",
                  f"{code} {r}")

        # --- palette route: невідома дія -> 503 bad action (маршрут існує)
        code, r = _http("POST", b + "/api/paint/palette",
                        {"action": "no_such_action", "value": None})
        check("palette POST route exists",
              code in (400, 503), f"{code} {r}")

        # --- has_drawings через scheme_defaults (авторитетне поле) --------
        code, dflt = _http("POST", b + "/api/paint/palette",
                           {"action": "scheme_defaults", "value": None})
        sd = ((dflt or {}).get("scheme_defaults") or {})
        has = bool((sd.get("save") or {}).get("has_drawings"))
        if not has:
            ops_seq = [0]

            def ev(t, x, y):
                ops_seq[0] += 1
                return _http("POST", b + "/api/paint/event",
                             {"t": t, "x": x, "y": y, "seq": ops_seq[0]})[1]
            _http("POST", b + "/api/paint/palette",
                  {"action": "tool", "value": "marker"})
            ev("press", 150, 150)
            ev("drag", 210, 190)
            ev("release", 210, 190)
            code, dflt = _http("POST", b + "/api/paint/palette",
                               {"action": "scheme_defaults", "value": None})
            sd = ((dflt or {}).get("scheme_defaults") or {})
            has = bool((sd.get("save") or {}).get("has_drawings"))
        check("canvas has drawings for save", has, str(sd.get("save")))

        fresh_name = "5e_gate_base"
        code, r = _http("POST", b + "/api/paint/palette",
                        {"action": "scheme_save",
                         "value": {"name": fresh_name, "desc": "gate 5e"}})
        check("scheme_save ok", code == 200 and (r or {}).get("scheme_ok"),
              f"{code} {str(r)[:200]}")
        # id свіжої схеми — зі списку (response scheme_save містить лише
        # scheme_ok/scheme_error; поле id у defaults не повертається)
        code, schemes_resp = _http("GET", b + "/api/schemes")
        items = (schemes_resp or {}).get("schemes") or []
        did = None
        for s in items:
            if isinstance(s, dict) and s.get("scheme_name") == fresh_name:
                did = s.get("drawing_id")
                break
        check("fresh scheme in list with id", bool(did), str(did))
        if not did:
            return

        # --- base round-trip on a FRESH scheme (id уже знайдено) --------
        q = urllib.parse.quote(did, safe="")
        code, bi = _http("GET", b + f"/api/paint/base_info?drawing_id={q}")
        check("base_info found", code == 200 and (bi or {}).get("found"),
              f"{code} {bi}")
        check("base_info fresh scheme not base",
              (bi or {}).get("is_base") is False, str(bi))
        check("base_info admin=True (dummy admin_settings)",
              (bi or {}).get("admin") is True, str(bi))
        # невідомий id -> 200 {found: False} (UI-дружній формат, не 404)
        code, bi_bad = _http(
            "GET", b + "/api/paint/base_info?drawing_id=no_such_id")
        check("base_info unknown -> found False",
              code == 200 and isinstance(bi_bad, dict)
              and bi_bad.get("found") is False, f"{code} {bi_bad}")

        code, r = _http("POST", b + "/api/paint/base",
                        {"drawing_id": did, "action": "toggle"})
        check("base make ok (admin)",
              code == 200 and (r or {}).get("base_ok")
              and (r or {}).get("is_base") is True, f"{code} {r}")
        code, bi2 = _http("GET", b + f"/api/paint/base_info?drawing_id={q}")
        check("base_info now base", (bi2 or {}).get("is_base") is True,
              str(bi2))

        # delete базової схеми адміном -> 200; RTDB-синк у temp падає
        # без admin_creds.json (спіймано у main, лише print) — локально
        # видалення відбувається
        code, r = _http("POST", b + "/api/paint/base",
                        {"drawing_id": did, "action": "delete"})
        check("base delete (admin) ok",
              code == 200 and (r or {}).get("base_ok"), f"{code} {r}")
        code, bi3 = _http("GET", b + f"/api/paint/base_info?drawing_id={q}")
        check("base_info gone after delete",
              code == 200 and isinstance(bi3, dict)
              and bi3.get("found") is False, f"{code} {bi3}")

        # scheme list must not contain the fresh scheme anymore
        code, schemes_resp = _http("GET", b + "/api/schemes")
        ids = [s.get("drawing_id")
               for s in ((schemes_resp or {}).get("schemes") or [])
               if isinstance(s, dict)]
        check("fresh scheme not in list", did not in ids, str(len(ids)))
    finally:
        app.stop()
        for fn, sha0 in sha_before.items():
            p = os.path.join(real_dir, fn)
            if os.path.isfile(p):
                check(f"D3 {fn} sha unchanged", _sha(p) == sha0)


# ==========================================================================
# Section 2 — live JS UI (pywebview shell)
# ==========================================================================
JS_UI_RUNNER = r'''
import json, sys, time
import webview

url = sys.argv[1]
result = {}

KICK = r"""
window.__e2e_5e = { done: false, steps: [] };
(async function () {
  var S = window.__e2e_5e;
  function log(k, v) { S.steps.push([k, v]); }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function el(id) { return document.getElementById(id); }
  function modalOpen() { var w = el("modalWrap"); return !!w && !w.hidden; }
  function status() { var s = el("palStatus"); return s ? s.textContent : ""; }
  function footBtns() {
    return Array.prototype.slice.call(document.querySelectorAll("#mFoot button"));
  }
  function clickByText(txt) {
    var b = footBtns().filter(function (x) { return x.textContent === txt; })[0];
    if (b) { b.click(); return true; }
    return false;
  }
  async function waitModal(ms) {
    for (var i = 0; i < ms / 100; i++) {
      if (modalOpen()) return true;
      await sleep(100);
    }
    return false;
  }
  async function waitClosed(ms) {
    for (var i = 0; i < ms / 100; i++) {
      if (!modalOpen()) return true;
      await sleep(100);
    }
    return false;
  }
  function errVisible(id) {
    var e = el(id);
    return !!e && e.style.display === "block" && !!e.textContent;
  }
  try {
    /* d1: groupSel має Public і він вибраний */
    var sel = el("groupSel");
    S.sel_present = !!sel;
    var opts = sel ? Array.prototype.slice.call(sel.options) : [];
    S.opt_count = opts.length;
    S.has_public = opts.some(function (o) { return o.value === "public"; });
    S.public_selected = !!(sel && sel.value === "public");
    S.first_label = opts.length ? opts[0].textContent : "";

    /* d2: token button hidden на Public (Tk ховає через btn.hidden) */
    var tk = el("btnToken");
    S.token_hidden = !!tk && (tk.hidden === true
      || tk.classList.contains("hidden"));

    /* d3: Base section info заповнений після boot/loadSchemes */
    await sleep(1500);
    var info = el("baseInfo");
    S.base_info_text = info ? info.textContent : "";
    S.base_info_filled = !!info && !!info.textContent
      && info.textContent !== "select a scheme";
    var del = el("btnBaseDelete");
    S.delete_enabled = !!del && !del.disabled;
    var tg = el("btnBaseToggle");
    S.toggle_disabled = tg ? tg.disabled : null;
    S.base_admin = S.base_info_text.indexOf("admin only") < 0;

    /* d4: DELETE -> модалка -> Cancel -> закрита, схема не зникла */
    if (S.delete_enabled) {
      del.click();
      S.del_modal = await waitModal(3000);
      if (S.del_modal) {
        clickByText("Cancel");
        S.del_cancel_closed = await waitClosed(3000);
      }
    }

    /* d5: Create -> порожня назва -> помилка в модалці -> Cancel */
    var bc = el("btnGroupCreate");
    S.create_btn = !!bc;
    if (bc) {
      bc.click();
      S.create_modal = await waitModal(3000);
      if (S.create_modal) {
        await sleep(150);
        clickByText("Create");
        await sleep(250);
        S.create_err = errVisible("gErr");
        S.create_still_open = modalOpen();
        clickByText("Cancel");
        S.create_cancelled = await waitClosed(3000);
      }
    }

    /* d6: Join -> короткий код -> помилка -> Cancel */
    var bj = el("btnGroupJoin");
    S.join_btn = !!bj;
    if (bj) {
      bj.click();
      S.join_modal = await waitModal(3000);
      if (S.join_modal) {
        await sleep(150);
        var gi = el("gCode");
        if (gi) gi.value = "X";
        clickByText("Join");
        await sleep(250);
        S.join_err = errVisible("gErr");   /* join bodyFn теж використовує gErr */
        S.join_still_open = modalOpen();
        clickByText("Cancel");
        S.join_cancelled = await waitClosed(3000);
      }
    }

    /* d7: Manage -> 403 register_first -> статус "group:", модалка НЕ
       відкривається (real POST, read-only guard) */
    var bm = el("btnGroupManage");
    S.manage_btn = !!bm;
    if (bm) {
      bm.click();
      await sleep(1200);
      S.manage_status = status();
      S.manage_status_group = S.manage_status.indexOf("group:") === 0;
      S.manage_modal_closed = !modalOpen();
    }

    /* d8: linked list render */
    var lk = el("linked");
    S.linked_text = lk ? lk.textContent : "";
    S.linked_filled = !!lk && !!lk.textContent.trim();

    log("done", true);
  } catch (e) {
    S.err = String(e && e.stack || e);
  }
  S.done = true;
})();
"""

result = {"runner_err": None, "steps": []}


def run():
    global result
    time.sleep(4.0)   # boot + loadGroups + loadSchemes (+ base_info)
    try:
        win.evaluate_js(KICK)
        deadline = time.time() + 90
        while time.time() < deadline:
            done = win.evaluate_js(
                "window.__e2e_5e ? window.__e2e_5e.done : false")
            if done is True:
                break
            time.sleep(0.3)
        data = win.evaluate_js("JSON.stringify(window.__e2e_5e || {})")
        parsed = json.loads(data or "{}")
        merged = {}
        for k, v in parsed.items():
            if k not in ("steps", "err", "done"):
                merged[k] = v
        for kv in parsed.get("steps") or []:
            if isinstance(kv, (list, tuple)) and len(kv) == 2:
                merged[kv[0]] = kv[1]
        if parsed.get("err"):
            merged["err"] = parsed["err"]
        result["steps"] = merged
    except Exception as e:  # noqa: BLE001
        result["runner_err"] = repr(e)
    time.sleep(0.2)
    win.destroy()

win = webview.create_window("e2e 5e", url, width=1280, height=860)
webview.start(run)
print("JS_RESULT:" + json.dumps(result, ensure_ascii=False))
'''


def section_live_js_ui() -> None:
    print("\n== 2. LIVE JS UI (groups + base + linked) ==")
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

    app = AppRun("sm_wot_5ejs_", PORT + 2)
    js_tmp = os.path.join(tempfile.gettempdir(), "sm_wot_5e_js.py")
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
        if isinstance(st, list):
            st = {k: v for k, v in st if isinstance(k, str)}
        check("JS UI: no in-page error", not st.get("err"), str(st.get("err")))
        check("JS UI: groupSel present", st.get("sel_present") is True)
        check("JS UI: Public option present",
              st.get("has_public") is True, str(st))
        check("JS UI: Public selected",
              st.get("public_selected") is True, str(st))
        check("JS UI: Public label non-empty",
              bool(st.get("first_label")), str(st.get("first_label")))
        check("JS UI: token hidden on Public",
              st.get("token_hidden") is True, str(st))
        check("JS UI: base info filled",
              st.get("base_info_filled") is True,
              str(st.get("base_info_text")))
        check("JS UI: delete enabled on scheme",
              st.get("delete_enabled") is True, str(st))
        # admin gating: "admin only" у тексті <=> кнопка toggle disabled
        if "base_admin" in st and "toggle_disabled" in st:
            expect_disabled = not st.get("base_admin")
            check("JS UI: toggle matches admin flag",
                  st.get("toggle_disabled") is expect_disabled,
                  str(st.get("toggle_disabled")) + " / "
                  + str(st.get("base_info_text")))
        check("JS UI: delete confirm opened",
              st.get("del_modal") is True, str(st))
        check("JS UI: delete cancel closes",
              st.get("del_cancel_closed") is True, str(st))
        check("JS UI: create modal opened",
              st.get("create_modal") is True, str(st))
        check("JS UI: create empty-name error shown",
              st.get("create_err") is True, str(st))
        check("JS UI: create error keeps modal",
              st.get("create_still_open") is True, str(st))
        check("JS UI: create cancel closes",
              st.get("create_cancelled") is True, str(st))
        check("JS UI: join modal opened",
              st.get("join_modal") is True, str(st))
        check("JS UI: join short-code error shown",
              st.get("join_err") is True, str(st))
        check("JS UI: join error keeps modal",
              st.get("join_still_open") is True, str(st))
        check("JS UI: join cancel closes",
              st.get("join_cancelled") is True, str(st))
        check("JS UI: manage -> group status",
              st.get("manage_status_group") is True,
              str(st.get("manage_status")))
        check("JS UI: manage no modal (guard)",
              st.get("manage_modal_closed") is True, str(st))
        check("JS UI: linked list rendered",
              st.get("linked_filled") is True, str(st.get("linked_text")))
    finally:
        try:
            if os.path.isfile(js_tmp):
                os.remove(js_tmp)
        except Exception:  # noqa: BLE001
            pass
        app.stop()
        for fn, sha0 in sha_before.items():
            p = os.path.join(real_dir, fn)
            if os.path.isfile(p):
                check(f"JS D3 {fn} sha unchanged", _sha(p) == sha0)


def main() -> int:
    print("GATE 5e: base schemes + groups + linked")
    section_static()
    section_live_http()
    section_live_js_ui()
    npass = sum(1 for _, o, _ in RESULTS if o)
    nfail = sum(1 for _, o, _ in RESULTS if not o)
    print(f"\n== RESULT: {npass} PASS, {nfail} FAIL, {len(SKIPS)} SKIP ==")
    for name, okv, detail in RESULTS:
        if not okv:
            print(f"  FAIL: {name} | {detail}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
