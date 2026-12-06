"""Gate 5c: community schemes download through the web bridge.

Sections:
  0. OFFLINE cores: painting_palette.build_community_items (merge, sources,
     gid__sid keys, required fields, sort).
  1. LIVE HTTP (temp APPDATA): /api/community/schemes (real RTDB), download
     add/replace/save_pc on a public scheme, error paths, D3 sha.
     Network-dependent part SKIPs gracefully when RTDB has no schemes.
  2. LIVE JS UI: #btnCommunity -> modal with filters+rows -> select -> Download
     -> choice modal (Cancel / Save to PC / Add / Replace) -> Add applies.

Run:  .venv-1\\Scripts\\python.exe test_community_download.py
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
PORT = 8798
DEFAULT_FILES = [
    "settings.json", "locales.json", "map_drawings.json",
    "service_messages.json", "popular_tanks_cache.json", "ai_builds_cache.json",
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


def section_offline() -> None:
    print("\n== 0. OFFLINE cores (build_community_items) ==")
    import painting_palette

    public = {
        "p1": {"map_id": "11_murovanka", "map_name": "Murovanka",
               "author_nickname": "Alpha", "created_at": "2026-01-02 10:00",
               "comment": "rush", "element_count": 5,
               "elements": [{"type": "marker"}], "author_id": "u1"},
        "p2": {"map_id": "06_ensk", "map_name": "Ensk",
               "author_nickname": "Beta", "created_at": "2026-01-03 11:00",
               "comment_en": "hold", "element_count": 2,
               "elements": [], "author_id": "u2"},
    }
    groups = {
        "g1": {"s1": {"map_id": "06_ensk", "map_name": "Ensk",
                      "author_nickname": "Gamma", "created_at": "2026-01-01",
                      "comment": "group scheme", "element_count": 3,
                      "elements": []}},
    }
    items = painting_palette.build_community_items(
        public, groups, {"g1": "My Group"})
    check("items: public + group merged (3)", len(items) == 3, str(len(items)))
    by_id = {it["scheme_id"]: it for it in items}
    check("items: public source", by_id.get("p1", {}).get("source") == "public")
    check("items: group key gid__sid", "g1__s1" in by_id,
          str(sorted(by_id)))
    g = by_id.get("g1__s1", {})
    check("items: group source + name",
          g.get("source") == "g1" and g.get("source_name") == "My Group",
          str(g.get("source_name")))
    check("items: comment_en preferred",
          by_id.get("p2", {}).get("comment") == "hold",
          str(by_id.get("p2", {}).get("comment")))
    check("items: comment truncated to 40",
          len(by_id.get("p2", {}).get("comment") or "") <= 40)
    check("items: sorted by created desc",
          [it["scheme_id"] for it in items] == ["p2", "p1", "g1__s1"],
          str([it["scheme_id"] for it in items]))
    check("items: author/created/el_count fields",
          by_id.get("p1", {}).get("author") == "Alpha"
          and by_id.get("p1", {}).get("created") == "2026-01-02"
          and by_id.get("p1", {}).get("el_count") == 5)
    check("items: elements preserved for download",
          by_id.get("p1", {}).get("elements") == [{"type": "marker"}])
    check("items: empty inputs -> []",
          painting_palette.build_community_items({}, {}, None) == [])

    # --- apply_download_choice (stub palette instance, no Tk) -------------
    from types import SimpleNamespace as NS

    def make_pal():
        p = object.__new__(painting_palette.DrawingPalette)
        saved = {"n": 0}
        redrawn = {"n": 0}
        painter = NS(
            drawings={},
            _undo_stack=[1, 2],
            _editing_idx=3,
            _group_schemes={},
            _scheme_downloaded_at={},
            data_mgr=NS(save_drawings=lambda d: saved.__setitem__("n", saved["n"] + 1)),
            redraw=lambda: redrawn.__setitem__("n", redrawn["n"] + 1),
        )
        p.painter = painter
        p.app = NS(_save_group_schemes_to_cache=lambda: None)
        p.exit_edit_mode = lambda: None   # Tk-glue stub
        p._saved = saved
        p._redrawn = redrawn
        return p

    el = {"type": "marker", "coords": [0.1, 0.1, 0.2, 0.2], "norm": "img"}
    item = {"scheme_id": "p1", "map_id": "11_murovanka",
            "map_name": "Murovanka", "elements": [el], "source": "public"}

    pal = make_pal()
    r = pal.apply_download_choice(item, "replace")
    check("apply replace: ok + exact list",
          r.get("ok") is True
          and pal.painter.drawings.get("11_murovanka") == [el],
          str(r))
    check("apply replace: undo cleared, edit idx reset, saved+redrawn",
          pal.painter._undo_stack == [] and pal.painter._editing_idx == -1
          and pal._saved["n"] == 1 and pal._redrawn["n"] == 1)

    pal = make_pal()
    pal.painter.drawings["11_murovanka"] = [el]
    r = pal.apply_download_choice(item, "add")
    check("apply add: existing + new (2)",
          r.get("ok") is True
          and len(pal.painter.drawings["11_murovanka"]) == 2,
          str(len(pal.painter.drawings["11_murovanka"])))

    all_item = {"scheme_id": "a1", "map_id": "all_maps",
                "map_name": "All Maps", "source": "public",
                "elements": {"drawings": {"m1": [el], "m2": [el, el]}}}
    pal = make_pal()
    r = pal.apply_download_choice(all_item, "replace")
    check("apply all_maps replace: new maps",
          r.get("ok") is True and len(pal.painter.drawings.get("m1", [])) == 1
          and len(pal.painter.drawings.get("m2", [])) == 2, str(r))
    pal = make_pal()
    pal.painter.drawings["m1"] = [el]
    r = pal.apply_download_choice(all_item, "add")
    check("apply all_maps add: merged",
          r.get("ok") is True
          and len(pal.painter.drawings.get("m1", [])) == 2, str(r))

    grp_item = {"scheme_id": "g1__s1", "map_id": "06_ensk",
                "map_name": "Ensk", "elements": [el], "source": "g1",
                "source_name": "My Group"}
    pal = make_pal()
    r = pal.apply_download_choice(grp_item, "link")
    check("apply link: stored in _group_schemes",
          r.get("ok") is True and r.get("linked") is True
          and "s1" in pal.painter._group_schemes,
          str(r))
    pal = make_pal()
    r = pal.apply_download_choice(item, "link")
    check("apply link: public scheme rejected",
          r.get("ok") is False and not pal.painter._group_schemes, str(r))


def section_live_http() -> None:
    print("\n== 1. LIVE HTTP (community list + download) ==")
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

    app = AppRun("sm_wot_5c_", PORT)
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
        dr_path = os.path.join(app.ud, "map_drawings.json")

        code, lst = _http("GET", base + "/api/community/schemes", timeout=40)
        check("community list: 200", code == 200, str(code))
        items = (lst or {}).get("schemes") or []
        if not items:
            skip("community download (add/replace/save_pc)",
                 "RTDB has no readable schemes (offline / empty)")
        else:
            check("community list: has items", True)
            meta_ok = all("elements" not in it for it in items)
            check("community list: metadata only (no elements)", meta_ok)
            fields_ok = all(
                all(k in it for k in ("scheme_id", "map_id", "author",
                                      "source", "el_count"))
                for it in items)
            check("community list: item fields", fields_ok)

            pick = next((it for it in items
                         if it.get("source") == "public"
                         and it.get("map_id") != "all_maps"
                         and (it.get("el_count") or 0) > 0), None)
            if pick is None:
                skip("download apply", "no suitable public scheme")
            else:
                map_id = pick["map_id"]
                n_el = int(pick.get("el_count") or 0)
                before = _dial(dr_path) if os.path.isfile(dr_path) else {}
                n_before = len(before.get(map_id) or [])

                code, r = _http("POST", base + "/api/community/download",
                                {"scheme_id": pick["scheme_id"],
                                 "action": "add"}, timeout=60)
                check("download add: ok", (r or {}).get("download_ok") is True,
                      str(r and r.get("download_error")))
                time.sleep(0.6)
                after = _dial(dr_path)
                check("download add: +el_count on the map",
                      len(after.get(map_id) or []) == n_before + n_el,
                      f"{len(after.get(map_id) or [])} vs {n_before + n_el}")

                code, r = _http("POST", base + "/api/community/download",
                                {"scheme_id": pick["scheme_id"],
                                 "action": "replace"}, timeout=60)
                check("download replace: ok",
                      (r or {}).get("download_ok") is True)
                time.sleep(0.6)
                after = _dial(dr_path)
                check("download replace: exact el_count",
                      len(after.get(map_id) or []) == n_el,
                      f"{len(after.get(map_id) or [])} vs {n_el}")

                code, r = _http("POST", base + "/api/community/download",
                                {"scheme_id": pick["scheme_id"],
                                 "action": "save_pc"}, timeout=60)
                df = (r or {}).get("download_file") or {}
                check("download save_pc: file payload",
                      (r or {}).get("download_ok") is True
                      and str(df.get("filename", "")).endswith(".json")
                      and isinstance(df.get("data"), (list, dict)),
                      str(df.get("filename")))

        code, r = _http("POST", base + "/api/community/download",
                        {"scheme_id": "nosuch", "action": "add"})
        check("unknown scheme -> 404", code == 404, str(code))
        code, r = _http("POST", base + "/api/community/download",
                        {"scheme_id": "x", "action": "explode"})
        check("bad action -> 400", code == 400, str(code))

        for fn, sha in sha_before.items():
            p = os.path.join(real_dir, fn)
            check(f"D3: real {fn} unchanged",
                  os.path.isfile(p) and _sha(p) == sha)
    finally:
        app.stop()


# =========================================================================
# 2. LIVE JS UI
# =========================================================================
JS_UI_RUNNER = r'''
import json, sys, time
import webview

url = sys.argv[1]
result = {}

KICK = r"""
window.__e2e_cd = { done: false, steps: [] };
(async function () {
  var S = window.__e2e_cd;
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
    /* детерміновані стаби community-ендпоінтів (API-секція покриває
       справжній bridge; тут перевіряємо UI-потік незалежно від RTDB) */
    var realFetch = window.fetch;
    window.fetch = function (u, o) {
      var s = String(u);
      if (s.indexOf("/api/community/schemes") >= 0) {
        return Promise.resolve(new Response(JSON.stringify({
          count: 2,
          schemes: [
            { scheme_id: "stub1", map_id: "11_murovanka",
              map_name: "Murovanka", author: "Alpha", created: "2026-01-02",
              comment: "rush", el_count: 5, source: "public",
              source_name: "Public" },
            { scheme_id: "stub2", map_id: "06_ensk",
              map_name: "Ensk", author: "Beta", created: "2026-01-01",
              comment: "hold", el_count: 2, source: "public",
              source_name: "Public" }
          ]
        }), { status: 200,
              headers: { "Content-Type": "application/json" } }));
      }
      if (s.indexOf("/api/community/download") >= 0) {
        return Promise.resolve(new Response(
          JSON.stringify({ download_ok: true }),
          { status: 200, headers: { "Content-Type": "application/json" } }));
      }
      return realFetch.apply(this, arguments);
    };
    S.stubbed = true;
    log("stubbed", true);
    try {
      var esv = new EventSource("/events");
      esv.addEventListener("view", function () { S.view_seen = true; });
    } catch (e) {}
    for (var vw = 0; vw < 120 && !S.view_seen; vw++) { await sleep(500); }
    await sleep(1200);
    log("view_seen", !!S.view_seen);

    el("btnCommunity").click();
    var opened = await waitModal(40000);
    log("modal_opened", opened);
    if (!opened) { log("status_no_modal", status()); S.done = true; return; }
    log("rows", document.querySelectorAll(".mrow").length);
    log("filters", document.querySelectorAll(".mfilter select").length);
    log("download_btn", !!footBtns().filter(function (b) {
      return b.textContent === "Download";
    }).length);
    var cb = document.querySelector(".mrow input");
    log("has_checkbox", !!cb);
    if (!cb) { clickByText("Cancel"); S.done = true; return; }
    cb.click();
    clickByText("Download");
    var choice = await waitModal(20000);
    log("choice_opened", choice);
    log("choice_buttons", footBtns().map(function (b) { return b.textContent; }));
    clickByText("Add");
    await waitClosed(15000);
    await sleep(1800);
    log("after_add_status", status());
    S.done = true;
  } catch (e) {
    S.err = String(e);
    S.done = true;
  }
})();
"""

POLL = "JSON.stringify(window.__e2e_cd && window.__e2e_cd.%s)"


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
        deadline = time.time() + 150
        while time.time() < deadline:
            if poll(win, "done", timeout=2) is True:
                break
        result["steps"] = poll(win, "steps", timeout=5) or []
        result["err"] = poll(win, "err", timeout=1)
    except Exception as e:  # noqa: BLE001
        result["runner_err"] = repr(e)
    time.sleep(0.2)
    win.destroy()


win = webview.create_window("SM WoT Assistant \u2014 5c", url,
                            width=1280, height=860)
webview.start(run)
print("JS_RESULT:" + json.dumps(result, ensure_ascii=False))
'''


def section_live_js_ui() -> None:
    print("\n== 2. LIVE JS UI (community dialog) ==")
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

    app = AppRun("sm_wot_5cjs_", PORT + 2)
    js_tmp = os.path.join(tempfile.gettempdir(), "sm_wot_5c_js.py")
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
              "runner_err" not in res, str(res.get("runner_err")))
        st = {}
        for k, v in res.get("steps") or []:
            st[k] = v
        check("JS UI: no in-page error", not st.get("err"), str(st.get("err")))
        check("JS UI: fetch stubs active", st.get("stubbed") is True)
        check("JS UI: community modal opened",
              st.get("modal_opened") is True, str(st.get("status_no_modal")))
        check("JS UI: rows rendered", st.get("rows") == 2, str(st.get("rows")))
        check("JS UI: three filter selects",
              st.get("filters") == 3, str(st.get("filters")))
        check("JS UI: checkbox present", st.get("has_checkbox") is True)
        check("JS UI: choice modal opened",
              st.get("choice_opened") is True)
        check("JS UI: choice buttons",
              st.get("choice_buttons")
              == ["Cancel", "Save to PC", "Add", "Replace"],
              str(st.get("choice_buttons")))
        check("JS UI: Add applied",
              str(st.get("after_add_status") or "")
              .startswith("community: downloaded 1"),
              str(st.get("after_add_status")))
        for fn, sha in sha_before.items():
            p = os.path.join(real_dir, fn)
            check(f"JS UI D3: real {fn} unchanged",
                  os.path.isfile(p) and _sha(p) == sha)
    except subprocess.TimeoutExpired:
        check("JS UI: finished in time", False, "timeout 220s")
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
    print("== GATE 5c: community download ==")
    section_offline()
    section_live_http()
    section_live_js_ui()
    passed = sum(1 for _n, ok, _d in RESULTS if ok)
    failed = len(RESULTS) - passed
    print(f"\n== GATE 5c: {passed} PASS, {failed} FAIL, {len(SKIPS)} SKIP ==")
    if failed:
        for name, ok, detail in RESULTS:
            if not ok:
                print(f"  FAILED: {name}  ({detail})")
    for name, reason in SKIPS:
        print(f"  SKIPPED: {name}  ({reason})")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
