"""Gate 5d: publish map/all through the web bridge (public + group).

Sections:
  0. OFFLINE cores: painting_palette.build_public_publish /
     publish_public_scope (guards, payload, wait async) and
     publish_group_scope (guards, create/upsert/mixed, errors) with
     monkeypatched firebase_* modules — no network.
  1. LIVE HTTP (temp APPDATA): /api/paint/publish_info fields,
     validation errors (bad scope / empty desc) and the unregistered
     guard — NO real publish (temp APPDATA has no identity.json).
  2. LIVE JS UI: #btnPublish -> modal with description textarea,
     empty-desc validation keeps the modal open, successful publish,
     duplicate-error path, #btnPublishAll scope. Stubs for
     publish_info/publish (API section covers the real bridge).

Run:  .venv-1\\Scripts\\python.exe test_publish_flow.py
"""
from __future__ import annotations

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
PORT = 8810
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
    import hashlib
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
# Section 0 — offline cores
# ==========================================================================

def section_offline() -> None:
    print("\n== 0. OFFLINE cores (publish public + group) ==")
    import firebase_drawings
    import firebase_groups
    import firebase_identity
    import painting_palette as pp
    from types import SimpleNamespace as NS

    orig = {}

    def patch(mod, name, val):
        orig[(mod.__name__, name)] = getattr(mod, name)
        setattr(mod, name, val)

    try:
        pub_calls = []
        auto = {"on": True}

        def fake_publish(**kw):
            pub_calls.append(kw)
            if auto["on"] and kw.get("on_done"):
                kw["on_done"](True, "Опубліковано!")

        patch(firebase_drawings, "publish_drawing", fake_publish)
        patch(firebase_identity, "is_registered", lambda: False)

        app = NS(current_map_eng="11_murovanka")
        painter = NS(drawings={"11_murovanka": [{"type": "marker"}]})

        ok_, err, _ = pp.build_public_publish(app, painter, "map")
        check("0.1 public: not registered",
              not ok_ and err == "register_first", str(err))
        r_ok, r_msg = pp.publish_public_scope(app, painter, "map", "d",
                                              wait=True)
        check("0.2 public: unregistered blocks send",
              r_ok is False and r_msg == "register_first" and not pub_calls,
              f"{r_ok} {r_msg} calls={len(pub_calls)}")

        patch(firebase_identity, "is_registered", lambda: True)
        ok_, err, _ = pp.build_public_publish(NS(current_map_eng=None),
                                              painter, "map")
        check("0.3 public: no map", not ok_ and err == "no_map", str(err))
        ok_, err, _ = pp.build_public_publish(NS(current_map_eng="x"),
                                              NS(drawings={}), "map")
        check("0.4 public: no drawings",
              not ok_ and err == "no_drawings", str(err))

        ok_, err, payload = pp.build_public_publish(app, painter, "map")
        check("0.5 public: map payload",
              ok_ and payload["map_id"] == "11_murovanka"
              and payload["elements_data"] == [{"type": "marker"}]
              and payload["title"] == payload["map_name"]
              and payload["map_name"], str(payload))

        painter_all = NS(drawings={"a": [1, 2], "b": [], "c": [3]})
        ok_, err, payload = pp.build_public_publish(
            NS(current_map_eng="a"), painter_all, "all")
        b = payload["elements_data"] if ok_ else {}
        import config
        check("0.6 public: all bundle",
              ok_ and b.get("type") == "all_maps"
              and sorted(b.get("drawings", {})) == ["a", "c"]
              and b.get("total_maps") == 2
              and b.get("total_elements") == 3
              and b.get("version") == config.load_version(),
              str(b))

        pub_calls.clear()
        r_ok, r_msg = pp.publish_public_scope(app, painter, "map",
                                              "привіт", wait=True)
        check("0.7 public: wait=True success",
              r_ok is True and r_msg == "Опубліковано!"
              and pub_calls
              and pub_calls[-1].get("comment") == "привіт"
              and pub_calls[-1].get("comment_en") == "привіт",
              f"{r_ok} {r_msg}")

        auto["on"] = False
        pub_calls.clear()
        got = []
        r_ok, r_msg = pp.publish_public_scope(
            app, painter, "map", "d2", wait=False,
            on_done=lambda o, m: got.append((o, m)))
        cb = pub_calls[-1].get("on_done") if pub_calls else None
        if cb:
            cb(True, "ok-async")
        check("0.8 public: wait=False delegates to on_done",
              r_ok is True and r_msg is None and got == [(True, "ok-async")],
              f"{r_ok} {r_msg} got={got}")
        auto["on"] = True

        # ---------------- group ----------------
        g = {"schemes": {}, "upd": [], "pub": [], "cache": 0}

        def fake_get(gid):
            return dict(g["schemes"])

        def fake_upd(gid, sid, **kw):
            g["upd"].append((gid, sid))
            return True, "ok"

        def fake_pub(**kw):
            g["pub"].append(kw)
            return "gid-new", True, "ok"

        patch(firebase_groups, "get_group_schemes", fake_get)
        patch(firebase_groups, "update_group_scheme", fake_upd)
        patch(firebase_groups, "publish_to_group", fake_pub)

        def bump():
            g["cache"] += 1

        gapp = NS(current_map_eng="11_murovanka",
                  active_group_id="g1",
                  _cached_groups={"g1": {"name": "Squad", "role": "officer"}},
                  _save_group_schemes_to_cache=bump)
        gpainter = NS(drawings={"11_murovanka": [{"type": "marker"}],
                                "06_ensk": [{"type": "arrow"}]},
                      _group_schemes={})

        patch(firebase_identity, "is_registered", lambda: False)
        res = pp.publish_group_scope(gapp, gpainter, "map", "d", "d")
        check("0.9 group: not registered",
              res.get("error") == "register_first", str(res))

        patch(firebase_identity, "is_registered", lambda: True)
        res = pp.publish_group_scope(
            NS(current_map_eng="11_murovanka", active_group_id="public",
               _cached_groups={}, _save_group_schemes_to_cache=bump),
            gpainter, "map", "d", "d")
        check("0.10 group: public group rejected",
              res.get("error") == "no_group", str(res))

        res = pp.publish_group_scope(
            NS(current_map_eng="11_murovanka", active_group_id="g1",
               _cached_groups={"g1": {"name": "S", "role": "member"}},
               _save_group_schemes_to_cache=bump),
            gpainter, "map", "d", "d")
        check("0.11 group: member cannot publish",
              res.get("error") == "not_officer", str(res))

        g["schemes"] = {}
        g["pub"].clear()
        res = pp.publish_group_scope(gapp, gpainter, "map", "d", "d")
        check("0.12 group: create path",
              res.get("ok") and res.get("published") == 1
              and res.get("mode") == "created"
              and g["pub"] and not g["upd"]
              and "gid-new" in gpainter._group_schemes
              and g["cache"] >= 1, str(res))

        g["schemes"] = {"s9": {"map_id": "11_murovanka"}}
        g["pub"].clear()
        g["upd"].clear()
        res = pp.publish_group_scope(gapp, gpainter, "map", "d2", "d2")
        check("0.13 group: upsert path",
              res.get("ok") and res.get("mode") == "updated"
              and g["upd"] == [("g1", "s9")] and not g["pub"]
              and "s9" in gpainter._group_schemes, str(res))

        g["schemes"] = {"s9": {"map_id": "11_murovanka"}}
        g["pub"].clear()
        g["upd"].clear()
        res = pp.publish_group_scope(gapp, gpainter, "all", "d", "d")
        check("0.14 group: all mixed (upsert + create)",
              res.get("ok") and res.get("published") == 2
              and res.get("total") == 2 and res.get("mode") == "mixed"
              and len(g["pub"]) == 1 and len(g["upd"]) == 1, str(res))

        def fake_pub_fail(**kw):
            g["pub"].append(kw)
            return None, False, "boom"

        patch(firebase_groups, "publish_to_group", fake_pub_fail)
        g["schemes"] = {}
        res = pp.publish_group_scope(gapp, gpainter, "map", "d", "d")
        check("0.15 group: network failure surfaces",
              not res.get("ok") and res.get("error") == "boom"
              and res.get("published") == 0 and res.get("errors") == 1,
              str(res))
    finally:
        for (mn, n), v in orig.items():
            setattr(sys.modules[mn], n, v)


# ==========================================================================
# Section 1 — live HTTP (temp APPDATA)
# ==========================================================================

def section_live_http() -> None:
    print("\n== 1. LIVE HTTP (publish_info + validation) ==")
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

    app = AppRun("sm_wot_5d_", PORT)
    try:
        if not app.start():
            check("bridge ready", False)
            return
        check("bridge ready", True)
        if app.settle_state() is None:
            check("state settled", False)
            return
        check("state settled", True)
        base = app.base()

        code, info = _http("GET", base + "/api/paint/publish_info",
                           timeout=20)
        check("publish_info: 200", code == 200, str(code))
        keys_ok = isinstance(info, dict) and all(
            k in info for k in ("registered", "map_id", "map_name",
                                "count_map", "count_all", "group"))
        check("publish_info: fields", keys_ok, str(info))
        check("publish_info: registered is bool",
              isinstance((info or {}).get("registered"), bool),
              str(info))
        check("publish_info: counts are ints",
              isinstance((info or {}).get("count_map"), int)
              and isinstance((info or {}).get("count_all"), int),
              str(info))

        code, r = _http("POST", base + "/api/paint/publish",
                        {"scope": "bogus", "description": "x"}, timeout=20)
        check("publish: bad scope 400",
              code == 400 and (r or {}).get("publish_error") == "bad_scope",
              f"{code} {r}")

        code, r = _http("POST", base + "/api/paint/publish",
                        {"scope": "map", "description": "   "}, timeout=20)
        check("publish: empty desc 400",
              code == 400 and (r or {}).get("publish_error")
              == "desc_required", f"{code} {r}")

        if (info or {}).get("registered"):
            skip("publish: unregistered guard",
                 "temp identity present — refusing to risk a real publish")
        else:
            code, r = _http("POST", base + "/api/paint/publish",
                            {"scope": "map", "description": "x"}, timeout=30)
            check("publish: unregistered guard 403",
                  code == 403 and (r or {}).get("publish_error")
                  == "register_first", f"{code} {r}")
    finally:
        app.stop()
        for fn, sha0 in sha_before.items():
            p = os.path.join(real_dir, fn)
            if os.path.isfile(p):
                check(f"D3 {fn} sha unchanged", _sha(p) == sha0)


# ==========================================================================
# Section 2 — live JS UI (pywebview shell + stubs)
# ==========================================================================

JS_UI_RUNNER = r'''
import json, sys, time
import webview

url = sys.argv[1]
result = {}

KICK = r"""
window.__e2e_pub = { done: false, steps: [] };
(async function () {
  var S = window.__e2e_pub;
  function log(k, v) { S.steps.push([k, v]); }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function el(id) { return document.getElementById(id); }
  function modalOpen() { var w = el("modalWrap"); return !!w && !w.hidden; }
  function status() { return el("palStatus").textContent; }
  function footBtns() {
    return Array.prototype.slice.call(document.querySelectorAll("#mFoot button"));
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
  function clickByText(txt) {
    var b = footBtns().filter(function (x) { return x.textContent === txt; })[0];
    if (b) { b.click(); return true; }
    return false;
  }
  try {
    /* детерміновані стаби publish-ендпоінтів (API-секція покриває
       справжній bridge; тут — UI-потік без реальних записів у RTDB) */
    var realFetch = window.fetch;
    window.__pub = { posts: [], mode: "ok" };
    window.fetch = function (u, o) {
      var s = String(u);
      if (s.indexOf("/api/paint/publish_info") >= 0) {
        return Promise.resolve(new Response(JSON.stringify({
          registered: true, map_id: "11_murovanka", map_name: "Murovanka",
          count_map: 3, count_all: 7, group: null
        }), { status: 200, headers: { "Content-Type": "application/json" } }));
      }
      if (s.indexOf("/api/paint/publish") >= 0) {
        var body = (o && o.body) ? JSON.parse(o.body) : {};
        window.__pub.posts.push(body);
        if (window.__pub.mode === "dup") {
          return Promise.resolve(new Response(
            JSON.stringify({ publish_ok: false,
                             publish_error: "duplicate" }),
            { status: 409,
              headers: { "Content-Type": "application/json" } }));
        }
        return Promise.resolve(new Response(
          JSON.stringify({ publish_ok: true, publish_msg: "Published!" }),
          { status: 200, headers: { "Content-Type": "application/json" } }));
      }
      return realFetch.apply(this, arguments);
    };
    S.stubbed = true;

    /* u1: PUBLISH -> модалка з textarea */
    var b = el("btnPublish");
    if (!b) { S.err = "no #btnPublish"; }
    else {
      b.click();
      S.modal_opened = await waitModal(3000);
      await sleep(200);
      S.has_ta = !!el("mDesc");
    }

    /* u2: порожній опис -> помилка, модалка лишається, POST немає */
    if (S.modal_opened) {
      clickByText("Publish");
      await sleep(300);
      var err = el("mDescErr");
      S.empty_err = !!err && err.style.display === "block"
                    && !!err.textContent;
      S.still_open = modalOpen();
      S.posts_after_empty = window.__pub.posts.length;
    }

    /* u3: заповнити -> Publish -> успіх */
    if (S.still_open) {
      el("mDesc").value = "hello world";
      clickByText("Publish");
      S.closed_after_ok = await waitClosed(3000);
      S.status_ok = status().indexOf("publish: Published!") === 0;
      S.post0 = window.__pub.posts[0] || null;
    }

    /* u4: duplicate -> статус + модалка закрита (як у Tk) */
    window.__pub.mode = "dup";
    el("btnPublish").click();
    S.modal2 = await waitModal(3000);
    if (S.modal2) {
      await sleep(150);
      el("mDesc").value = "dup desc";
      clickByText("Publish");
      await sleep(600);
      S.dup_status = status().indexOf("duplicate description") >= 0;
      S.dup_closed = !modalOpen();
      S.posts_total = window.__pub.posts.length;
    }

    /* u5: PUBLISH ALL */
    window.__pub.mode = "ok";
    el("btnPublishAll").click();
    S.modal3 = await waitModal(3000);
    if (S.modal3) {
      await sleep(150);
      el("mDesc").value = "all desc";
      clickByText("Publish");
      await waitClosed(3000);
      S.post_last = window.__pub.posts[window.__pub.posts.length - 1] || null;
    }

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
    time.sleep(3.0)   # дати сторінці завантажитись (boot + SSE)
    try:
        win.evaluate_js(KICK)
        deadline = time.time() + 90
        while time.time() < deadline:
            done = win.evaluate_js(
                "window.__e2e_pub ? window.__e2e_pub.done : false")
            if done is True:
                break
            time.sleep(0.3)
        data = win.evaluate_js("JSON.stringify(window.__e2e_pub || {})")
        parsed = json.loads(data or "{}")
        # властивості S (stubbed, modal_opened, ...) + пари з steps[]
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


win = webview.create_window("e2e publish", url, width=1280, height=860)
webview.start(run)
print("JS_RESULT:" + json.dumps(result, ensure_ascii=False))
'''


def section_live_js_ui() -> None:
    print("\n== 2. LIVE JS UI (publish dialog) ==")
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

    app = AppRun("sm_wot_5djs_", PORT + 2)
    js_tmp = os.path.join(tempfile.gettempdir(), "sm_wot_5d_js.py")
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
        if isinstance(st, list):   # формат пар [k, v]
            st = {k: v for k, v in st if isinstance(k, str)}
        check("JS UI: no in-page error", not st.get("err"), str(st.get("err")))
        check("JS UI: fetch stubs active", st.get("stubbed") is True)
        check("JS UI: publish modal opened",
              st.get("modal_opened") is True, str(st))
        check("JS UI: description textarea present",
              st.get("has_ta") is True, str(st))
        check("JS UI: empty desc shows error",
              st.get("empty_err") is True, str(st))
        check("JS UI: empty desc keeps modal open",
              st.get("still_open") is True, str(st))
        check("JS UI: empty desc sends no POST",
              st.get("posts_after_empty") == 0,
              str(st.get("posts_after_empty")))
        check("JS UI: publish closes modal",
              st.get("closed_after_ok") is True, str(st))
        check("JS UI: success status",
              st.get("status_ok") is True, str(status_of(st)))
        p0 = st.get("post0") or {}
        check("JS UI: map publish payload",
              p0.get("scope") == "map"
              and p0.get("description") == "hello world", str(p0))
        check("JS UI: duplicate keeps flow (status)",
              st.get("dup_status") is True, str(st))
        check("JS UI: duplicate closes modal",
              st.get("dup_closed") is True, str(st))
        check("JS UI: dup attempt recorded",
              st.get("posts_total") == 2, str(st.get("posts_total")))
        check("JS UI: publish-all modal opened",
              st.get("modal3") is True, str(st))
        last = st.get("post_last") or {}
        check("JS UI: all publish payload",
              last.get("scope") == "all"
              and last.get("description") == "all desc", str(last))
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


def status_of(st) -> str:
    return str(st.get("status_ok"))


def main() -> int:
    print("GATE 5d: publish map/all (public + group)")
    section_offline()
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
