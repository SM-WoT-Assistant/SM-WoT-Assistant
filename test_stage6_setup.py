"""Gate 6: SETUP view (tiles + filters + tank detail) through the web bridge.

Sections:
  0. STATIC: AST (stats_ai/web_bridge/main) + node --check (app.js, setup.js).
  1. LIVE HTTP (temp APPDATA): /api/setup/filters structure, /api/setup/tiles
     (default + search/tier/class/nation + empty), /api/setup/tank/<tag>
     (full shape + icon files served by /api/icons incl. extrated_icons root
     and traversal guard), POST /api/view round-trip (ai_stats/maps/bogus),
     /api/state view field. Real files keep sha256 (D3).
  2. LIVE JS UI (pywebview shell): SETUP tab click -> tiles + filter rows,
     body.v_ai hides palette, search empty-state (debounce), tile -> detail
     (TTH/crew sections, back button), MAPS tab -> server view maps,
     back to SETUP -> server view ai_stats.
  3. TK SMOKE (subprocess, temp APPDATA): full app init, default filtered
     items, the extracted Tk detail path (_finish_tank_detail — riskiest
     diff), plus the JSON cores (collect_tiles_json / collect_tank_detail_json)
     and filter constants.

Run:  .venv-1\\Scripts\\python.exe test_stage6_setup.py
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
PORT = 8816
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


def _http_raw(url: str, timeout=30) -> int:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            r.read(64)
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:  # noqa: BLE001
        return 0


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
         os.path.join(ROOT, "stats_ai.py"),
         os.path.join(ROOT, "web_bridge.py"),
         os.path.join(ROOT, "main.py")],
        capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=60, cwd=ROOT,
    )
    check("static: AST 3 files", r.returncode == 0 and "AST OK" in r.stdout,
          (r.stdout + r.stderr)[-300:])
    for js in ("app.js", "setup.js"):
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

    app = AppRun("sm_wot_6http_", PORT)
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

        # --- /api/setup/filters ----------------------------------------
        code, f = _http("GET", b + "/api/setup/filters")
        check("filters GET 200", code == 200 and isinstance(f, dict),
              f"{code} {str(f)[:200]}")
        f = f if isinstance(f, dict) else {}
        tiers = f.get("tiers") or []
        check("filters tiers=11", len(tiers) == 11, str(len(tiers)))
        check("filters tier keys 1..11",
              [t.get("key") for t in tiers] == list(range(1, 12)),
              str([t.get("key") for t in tiers]))
        check("filters romans non-empty",
              all(t.get("roman") for t in tiers),
              str([t.get("roman") for t in tiers]))
        classes = f.get("classes") or []
        check("filters classes=5", len(classes) == 5, str(classes))
        glyphs = f.get("class_glyphs") or {}
        check("filters glyph LT=':'",
              glyphs.get("LT") == ":", str(glyphs))
        check("filters glyph SPG='-'",
              glyphs.get("SPG") == "-", str(glyphs))
        nations = f.get("nations") or []
        check("filters nations=11", len(nations) == 11, str(len(nations)))
        usa = next((n for n in nations if n.get("key") == "USA"), {})
        check("filters usa flag clean_nations/usa.png",
              usa.get("flag") == "clean_nations/usa.png", str(usa))
        check("filters search_placeholder non-empty",
              bool(f.get("search_placeholder")),
              str(f.get("search_placeholder")))

        # --- /api/setup/tiles (default) --------------------------------
        code, t = _http("GET", b + "/api/setup/tiles")
        check("tiles GET 200", code == 200 and isinstance(t, dict),
              f"{code}")
        t = t if isinstance(t, dict) else {}
        items = t.get("items") or []
        check("tiles default non-empty",
              t.get("is_default") is True and t.get("total", 0) > 0,
              f'{t.get("total")} {t.get("is_default")}')
        check("tiles items==total", len(items) == t.get("total"),
              f'{len(items)} vs {t.get("total")}')
        if items:
            it0 = items[0]
            need = ("tag", "name", "roman", "cls", "nation", "prem",
                    "icon", "flag", "clean_name")
            check("tiles item keys", all(k in it0 for k in need),
                  str(list(it0.keys())))
            # резолвер віддає bare-файл відносно extracted_icons/ (паритет
            # з Tk-join) — без префікса каталогу
            check("tiles icon bare under extracted_icons",
                  "/" not in str(it0.get("icon", ""))
                  and str(it0.get("icon", "")).endswith(".png"),
                  str(it0.get("icon")))
            check("tiles roman valid",
                  it0.get("roman") in [x["roman"] for x in tiers]
                  or bool(it0.get("roman")), str(it0.get("roman")))
            # alpha-bbox crop для максимального танка без обрізання
            crop_ok = True
            crop_n = 0
            for it in (items or [])[:10]:
                if not it.get("icon"):
                    continue
                cr = it.get("crop")
                crop_n += 1
                if not (isinstance(cr, dict) and all(
                        isinstance(cr.get(k), (int, float))
                        and 0 <= cr.get(k, -1) < 1
                        for k in ("l", "t", "r", "b"))
                        and cr.get("l", 1) + cr.get("r", 1) < 1
                        and cr.get("t", 1) + cr.get("b", 1) < 1):
                    crop_ok = False
                    break
            check("tiles crop fractions", crop_n > 0 and crop_ok,
                  f"n={crop_n} ok={crop_ok}")

        # --- search / tier / class / nation / empty --------------------
        tag0 = items[0]["tag"] if items else "105_germany"
        q = urllib.parse.quote(tag0, safe="")
        code, ts = _http("GET", b + f"/api/setup/tiles?search={q}")
        check("tiles search by tag >=1",
              code == 200 and (ts or {}).get("total", 0) >= 1,
              f'{code} {(ts or {}).get("total")}')

        code, tt = _http("GET", b + "/api/setup/tiles?tier=8")
        t8 = (tt or {}).get("items") or []
        check("tiles tier=8 all VIII",
              code == 200 and len(t8) > 0
              and all(x.get("roman") == "VIII" for x in t8),
              f'{code} {len(t8)}')

        code, tc = _http("GET", b + "/api/setup/tiles?class=HT")
        tht = (tc or {}).get("items") or []
        check("tiles class=HT all HT",
              code == 200 and len(tht) > 0
              and all(x.get("cls") == "HT" for x in tht),
              f'{code} {len(tht)}')

        code, tn = _http("GET", b + "/api/setup/tiles?nation=USSR")
        tur = (tn or {}).get("items") or []
        check("tiles nation=USSR all ussr",
              code == 200 and len(tur) > 0
              and all(str(x.get("nation", "")).lower() == "ussr"
                      for x in tur), f'{code} {len(tur)}')

        code, te = _http("GET",
                         b + "/api/setup/tiles?search=zzz_no_such_tank_qq")
        check("tiles empty result + empty_msg",
              code == 200 and (te or {}).get("total") == 0
              and bool((te or {}).get("empty_msg")),
              f'{code} {te}')

        # --- /api/setup/tank/<tag> -------------------------------------
        code, d = _http("GET", b + "/api/setup/tank/" + q)
        check("tank detail GET 200", code == 200 and isinstance(d, dict),
              f"{code} {str(d)[:200]}")
        d = d if isinstance(d, dict) else {}
        dneed = ("tag", "name", "roman", "cls", "nation", "prem", "icon",
                 "flag", "tth_rows", "equipment_1", "equipment_2",
                 "consumables_1", "consumables_2", "ammo", "crew",
                 "field_mods", "sections")
        check("tank detail keys", all(k in d for k in dneed),
              str([k for k in dneed if k not in d]))
        check("tank detail tth_rows non-empty",
              len(d.get("tth_rows") or []) > 0,
              str(len(d.get("tth_rows") or [])))
        check("tank detail crew is list", isinstance(d.get("crew"), list),
              str(type(d.get("crew"))))
        check("tank detail icon bare under extracted_icons",
              "/" not in str(d.get("icon", ""))
              and str(d.get("icon", "")).endswith(".png"),
              str(d.get("icon")))
        secs = d.get("sections") or {}
        # JS-рендер використовує тільки ці 5 ключів (ТТХ-голий .dgrid)
        check("tank detail sections labels",
              all(secs.get(k) for k in
                  ("equipment", "consumables", "ammo", "crew",
                   "field_mod")), str(secs))

        # --- /api/icons: both roots + traversal ------------------------
        icon_rel = d.get("icon") or ""
        code_i = _http_raw(b + "/api/icons/" + icon_rel)
        check("icons extrated_icons 200", code_i == 200, str(code_i))
        tth0 = (d.get("tth_rows") or [{}])[0].get("icon") or ""
        code_t = _http_raw(b + "/api/icons/" + urllib.parse.quote(tth0,
                                                                  safe="/"))
        check("icons tth 200", code_t == 200, f"{code_t} {tth0}")
        code_f = _http_raw(b + "/api/icons/clean_nations/usa.png")
        check("icons flag 200", code_f == 200, str(code_f))
        code_x = _http_raw(b + "/api/icons/%2e%2e%2f%2e%2e%2fconfig.py")
        check("icons traversal rejected", code_x == 404, str(code_x))
        code_x2 = _http_raw(
            b + "/api/icons/extrated_icons/%2e%2e%2f%2e%2e%2fconfig.py")
        check("icons traversal rejected (2nd root)",
              code_x2 == 404, str(code_x2))

        # --- POST /api/view round-trip ---------------------------------
        code, r = _http("POST", b + "/api/view", {"name": "ai_stats"})
        check("view ai_stats 200", code == 200 and (r or {}).get("ok"),
              f"{code} {r}")
        code, st = _http("GET", b + "/api/state")
        check("state view=ai_stats",
              code == 200 and (st or {}).get("view") == "ai_stats",
              str((st or {}).get("view")))
        code, r = _http("POST", b + "/api/view", {"name": "maps"})
        check("view maps 200", code == 200 and (r or {}).get("ok"),
              f"{code} {r}")
        code, st = _http("GET", b + "/api/state")
        check("state view=maps",
              code == 200 and (st or {}).get("view") == "maps",
              str((st or {}).get("view")))
        code, r = _http("POST", b + "/api/view", {"name": "bogus_view"})
        check("view bogus 400", code == 400, f"{code} {r}")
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
window.__e2e_6 = { done: false, steps: {} };
(async function () {
  var S = window.__e2e_6;
  var E = S.steps;
  function el(id) { return document.getElementById(id); }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  async function wait(fn, ms) {
    for (var i = 0; i < ms / 100; i++) { if (fn()) return true; await sleep(100); }
    return fn();
  }
  function tileCount() { return document.querySelectorAll("#tiles .tile").length; }
  function hasEmpty() { return !!document.querySelector("#tiles .tempty"); }
  try {
    /* d1: SETUP tab -> tiles + filter rows + body.v_ai */
    var vbtn = document.querySelector('.vbtn[data-view="ai_stats"]');
    E.setup_btn = !!vbtn;
    if (vbtn) vbtn.click();
    E.tiles_loaded = await wait(function () { return tileCount() > 0 || hasEmpty(); }, 12000);
    E.tile_count = tileCount();
    E.tier_btns = el("tierRow") ? el("tierRow").children.length : 0;
    E.class_btns = el("classRow") ? el("classRow").children.length : 0;
    E.nation_btns = el("nationRow") ? el("nationRow").children.length : 0;
    E.body_ai = document.body.classList.contains("v_ai");
    var pal = el("palette");
    E.palette_hidden = !!pal && getComputedStyle(pal).display === "none";

    /* d2: server view follows the tab */
    var st = await fetch("/api/state", { cache: "no-store" }).then(function (r) { return r.json(); });
    E.server_view1 = st.view;

    /* d3: search "zzz" -> empty state, clear -> tiles back (debounce 500ms) */
    var search = el("tankSearch");
    E.search_present = !!search;
    if (search) {
      search.value = "zzz_no_such_tank_qq";
      search.dispatchEvent(new Event("input", { bubbles: true }));
      E.empty_shown = await wait(hasEmpty, 5000);
      E.tiles_gone_on_empty = tileCount() === 0;
      search.value = "";
      search.dispatchEvent(new Event("input", { bubbles: true }));
      E.tiles_back = await wait(function () { return tileCount() > 0; }, 5000);
    }

    /* d3b: геометрія плитки (260 квадрат, бокс 190, meta x2, напис 1 рядок) */
    var t1 = document.querySelector("#tiles .tile");
    var tb = t1 ? t1.querySelector(".ticonbox") : null;
    E.box_h = tb ? Math.round(tb.getBoundingClientRect().height) : 0;
    E.tile_square = !!t1 && Math.abs(t1.clientHeight - t1.clientWidth) <= 1;
    var nm = t1 ? t1.querySelector(".tname") : null;
    E.name_nowrap = !!nm && getComputedStyle(nm).whiteSpace === "nowrap";
    var fl = t1 ? t1.querySelector(".tflag") : null;
    E.flag_w = fl ? Math.round(fl.getBoundingClientRect().width) : 0;
    var meta = t1 ? t1.querySelector(".tmeta") : null;
    E.meta_pad = meta
      ? getComputedStyle(meta).paddingLeft + "/" + getComputedStyle(meta).paddingRight
      : "";
    E.tile_pad = t1 ? getComputedStyle(t1).paddingLeft : "";
    var rm = t1 ? t1.querySelector(".troman") : null;
    E.roman_fs = rm ? Math.round(parseFloat(getComputedStyle(rm).fontSize)) : 0;
    E.roman_weight = rm ? getComputedStyle(rm).fontWeight : "";
    var frows = document.querySelectorAll("#setupFilters .frow");
    E.filters_row = frows.length === 3
      && frows[0].offsetTop === frows[1].offsetTop
      && frows[1].offsetTop === frows[2].offsetTop;
    E.filter_sep = frows.length >= 2
      && getComputedStyle(frows[1]).borderLeftWidth === "1px";
    var ic = t1 ? t1.querySelector(".ticon") : null;
    E.icon_in_box = !!ic && !!tb && tb.contains(ic);

    /* d4: tile -> detail (hero + TTH + crew), back -> grid.
       ВАЖЛИВО: перевіряємо COMPUTED display, а не властивість .hidden —
       баг 08.12.2026: display:grid перебивав [hidden], деталка малювалась
       ПІД плитками, а assert на .hidden цього не ловив. */
    var t0 = document.querySelector("#tiles .tile");
    E.tile0 = !!t0;
    if (t0) {
      t0.click();
      E.detail_open = await wait(function () {
        var dd = el("tankDetail");
        return !!dd && getComputedStyle(dd).display !== "none"
          && dd.innerHTML.length > 200;
      }, 6000);
      var dd = el("tankDetail");
      E.detail_len = dd ? dd.innerHTML.length : 0;
      E.back_visible = !!(el("btnSetupBack") && !el("btnSetupBack").hidden);
      E.tiles_hidden = !!el("tiles")
        && getComputedStyle(el("tiles")).display === "none"
        && getComputedStyle(el("setupFilters")).display === "none"
        && getComputedStyle(el("tankSearch")).display === "none";
      var dr = dd ? dd.getBoundingClientRect() : null;
      E.detail_in_place = !!dr && dr.top < 250;
      E.detail_has_hero = !!(dd && dd.querySelector(".dhero")
        && dd.querySelector(".dhero-img img"));
      E.detail_has_cols = !!(dd && dd.querySelector(".dcols"));
      E.detail_has_tth = !!(dd && dd.innerHTML.indexOf("dgrid") >= 0);
      E.detail_has_crew = !!(dd && dd.innerHTML.indexOf("crow") >= 0);
      E.detail_has_equip = !!(dd && dd.innerHTML.indexOf("dsec") >= 0);
      el("btnSetupBack").click();
      E.detail_closed = await wait(function () {
        var x = el("tankDetail");
        return !!x && getComputedStyle(x).display === "none"
          && getComputedStyle(el("tiles")).display !== "none"
          && tileCount() > 0;
      }, 5000);
    }

    /* d5: MAPS tab -> server view maps + palette back */
    var mb = document.querySelector('.vbtn[data-view="maps"]');
    if (mb) mb.click();
    await sleep(900);
    E.body_ai_gone = !document.body.classList.contains("v_ai");
    var st2 = await fetch("/api/state", { cache: "no-store" }).then(function (r) { return r.json(); });
    E.server_view2 = st2.view;

    /* d6: back to SETUP -> server view ai_stats again */
    if (vbtn) vbtn.click();
    await sleep(900);
    var st3 = await fetch("/api/state", { cache: "no-store" }).then(function (r) { return r.json(); });
    E.server_view3 = st3.view;
    E.body_ai_again = document.body.classList.contains("v_ai");
    var p2 = el("palette");
    E.palette_hidden_again = !!p2 && getComputedStyle(p2).display === "none";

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
    time.sleep(4.0)   # boot + loadState + boot IIFE
    try:
        win.evaluate_js(KICK)
        deadline = time.time() + 90
        while time.time() < deadline:
            done = win.evaluate_js(
                "window.__e2e_6 ? window.__e2e_6.done : false")
            if done is True:
                break
            time.sleep(0.3)
        data = win.evaluate_js("JSON.stringify(window.__e2e_6 || {})")
        parsed = json.loads(data or "{}")
        result["steps"] = parsed.get("steps") or {}
        if parsed.get("err"):
            result["steps"]["err"] = parsed["err"]
    except Exception as e:  # noqa: BLE001
        result["runner_err"] = repr(e)
    time.sleep(0.2)
    win.destroy()

win = webview.create_window("e2e 6", url, width=1280, height=860)
webview.start(run)
print("JS_RESULT:" + json.dumps(result, ensure_ascii=False))
'''


def section_live_js_ui() -> None:
    print("\n== 2. LIVE JS UI (SETUP tiles/detail + view switch) ==")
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

    app = AppRun("sm_wot_6js_", PORT + 2)
    js_tmp = os.path.join(tempfile.gettempdir(), "sm_wot_6_js.py")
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

        check("JS UI: SETUP tab present", st.get("setup_btn") is True, str(st))
        check("JS UI: tiles loaded",
              st.get("tiles_loaded") is True, str(st))
        check("JS UI: tile_count > 0",
              (st.get("tile_count") or 0) > 0, str(st.get("tile_count")))
        check("JS UI: tier row 11 buttons",
              st.get("tier_btns") == 11, str(st.get("tier_btns")))
        check("JS UI: class row 5 buttons",
              st.get("class_btns") == 5, str(st.get("class_btns")))
        check("JS UI: nation row 11 buttons",
              st.get("nation_btns") == 11, str(st.get("nation_btns")))
        check("JS UI: body.v_ai set", st.get("body_ai") is True, str(st))
        check("JS UI: palette hidden in SETUP",
              st.get("palette_hidden") is True, str(st))
        check("JS UI: server view ai_stats (1)",
              st.get("server_view1") == "ai_stats",
              str(st.get("server_view1")))

        check("JS UI: search input present",
              st.get("search_present") is True, str(st))
        check("JS UI: search empty state shown",
              st.get("empty_shown") is True, str(st))
        check("JS UI: tiles cleared on empty",
              st.get("tiles_gone_on_empty") is True, str(st))
        check("JS UI: tiles back after clear",
              st.get("tiles_back") is True, str(st))
        check("JS UI: icon box 186px", st.get("box_h") == 186,
              str(st.get("box_h")))
        check("JS UI: tile stays square",
              st.get("tile_square") is True, str(st))
        check("JS UI: name single line",
              st.get("name_nowrap") is True, str(st))
        check("JS UI: flag 42px (-20%)",
              st.get("flag_w") == 42, str(st.get("flag_w")))
        check("JS UI: tile padding 6px uniform",
              st.get("tile_pad") == "6px", str(st.get("tile_pad")))
        check("JS UI: meta no extra padding",
              st.get("meta_pad") == "0px/0px", str(st.get("meta_pad")))
        check("JS UI: roman 21px",
              st.get("roman_fs") == 21, str(st.get("roman_fs")))
        check("JS UI: roman not bold",
              st.get("roman_weight") == "400", str(st.get("roman_weight")))
        check("JS UI: filters in one row",
              st.get("filters_row") is True, str(st))
        check("JS UI: filter group separator",
              st.get("filter_sep") is True, str(st))
        check("JS UI: icon inside box",
              st.get("icon_in_box") is True, str(st))

        check("JS UI: tile clickable", st.get("tile0") is True, str(st))
        check("JS UI: detail opened", st.get("detail_open") is True, str(st))
        check("JS UI: detail html long",
              (st.get("detail_len") or 0) > 500,
              str(st.get("detail_len")))
        check("JS UI: back button visible",
              st.get("back_visible") is True, str(st))
        check("JS UI: tiles hidden in detail (computed)",
              st.get("tiles_hidden") is True, str(st))
        check("JS UI: detail replaces tiles in place",
              st.get("detail_in_place") is True, str(st))
        check("JS UI: detail has hero image",
              st.get("detail_has_hero") is True, str(st))
        check("JS UI: detail has columns",
              st.get("detail_has_cols") is True, str(st))
        check("JS UI: detail has TTH grid",
              st.get("detail_has_tth") is True, str(st))
        check("JS UI: detail has crew rows",
              st.get("detail_has_crew") is True, str(st))
        check("JS UI: detail has sections",
              st.get("detail_has_equip") is True, str(st))
        check("JS UI: back closes detail (computed)",
              st.get("detail_closed") is True, str(st))

        check("JS UI: body.v_ai removed on MAPS",
              st.get("body_ai_gone") is True, str(st))
        check("JS UI: server view maps",
              st.get("server_view2") == "maps",
              str(st.get("server_view2")))
        check("JS UI: server view ai_stats (2)",
              st.get("server_view3") == "ai_stats",
              str(st.get("server_view3")))
        check("JS UI: body.v_ai again",
              st.get("body_ai_again") is True, str(st))
        check("JS UI: palette hidden again",
              st.get("palette_hidden_again") is True, str(st))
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


# ==========================================================================
# Section 3 — Tk smoke (subprocess: full init + detail core + JSON cores)
# ==========================================================================
SMOKE6_SCRIPT = r'''
import json
import os
import sys

ROOT = sys.argv[1]
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import tkinter as tk
import main as m
import stats_ai as S

res = {}


def ck(name, ok, detail=""):
    res[name] = {"ok": bool(ok), "detail": str(detail)[:300]}


root = tk.Tk()
root.withdraw()
app = m.WotAssistantHQ(root)
sa = app.stats_ai_module
try:
    items, is_def = sa._collect_filtered_items()
    ck("filtered_default", bool(items) and is_def,
       f"{len(items)} default={is_def}")
    tag = items[0][0]
    info = sa._collect_tank_data(tag)
    ck("collect_tank_data", isinstance(info, dict) and "tth" in info,
       str(list(info.keys()) if isinstance(info, dict) else type(info)))
    # НАЙРИЗИКОВАНІШИЙ ДИФ: Tk-деталь після виділення ядер.
    # Гард _finish_tank_detail: active_tank is None -> return (атрибут
    # встановлює реальний _on_tank_select, рядок 2059).
    sa.active_tank = tag
    sa._finish_tank_detail(info)
    n_title = len(sa.ai_title_frame.winfo_children())
    n_tth = len(sa.ai_tth_frame.winfo_children())
    n_crew = len(sa.ai_crew_frame.winfo_children())
    ck("tk_detail_rendered",
       n_title > 0 and n_tth > 0 and n_crew > 0,
       f"title={n_title} tth={n_tth} crew={n_crew}")
    # чисті ядра (web-шлях)
    tth_rows = sa._build_tth_rows(info.get("tth") or {})
    ck("tth_rows", len(tth_rows) > 0, str(len(tth_rows)))
    tiles = sa.collect_tiles_json()
    ck("tiles_json", tiles.get("total", 0) > 0 and tiles.get("is_default") is True,
       f'{tiles.get("total")} {tiles.get("is_default")}')
    t2 = sa.collect_tiles_json(search_q=tag)
    ck("tiles_search_tag", t2.get("total", 0) >= 1, f'{t2.get("total")} q={tag}')
    det = sa.collect_tank_detail_json(tag)
    need = ("tth_rows", "equipment_1", "crew", "field_mods", "sections", "icon")
    ck("detail_json_keys", all(k in det for k in need),
       str([k for k in need if k not in det]))
    ck("detail_tth_nonempty", len(det.get("tth_rows") or []) > 0,
       str(len(det.get("tth_rows") or [])))
    icon = (det.get("tth_rows") or [{}])[0].get("icon") or ""
    # icon вже rel відносно extracted_icons/ (напр. "tth/relativeArmor.png")
    p = os.path.join(ROOT, "extracted_icons", icon)
    ck("tth_icon_on_disk", os.path.isfile(p), p)
    ck("const_lengths",
       len(S.ROMAN_TIERS) == 11 and len(S.CLASS_FILTER_KEYS) == 5
       and len(S.NATION_FILTERS) == 11,
       f"{len(S.ROMAN_TIERS)}/{len(S.CLASS_FILTER_KEYS)}/{len(S.NATION_FILTERS)}")
    t3 = sa.collect_tiles_json(search_q="zzz_no_such_tank_qq")
    ck("tiles_empty", t3.get("total") == 0 and bool(t3.get("empty_msg")),
       str(t3.get("total")))
    ck("glyphs_const", S.XVM_CLASS_GLYPHS.get("LT") == ":",
       str(S.XVM_CLASS_GLYPHS))
finally:
    try:
        root.destroy()
    except Exception:
        pass
print("SMOKE6_RESULT:" + json.dumps(res, ensure_ascii=False))
'''


def section_tk_smoke() -> None:
    print("\n== 3. TK SMOKE (full init + detail + JSON cores) ==")
    if _mutex_busy():
        check("TK smoke: mutex free", False, "real app running")
        return
    check("TK smoke: mutex free", True)

    tmp = tempfile.mkdtemp(prefix="sm_wot_6tk_")
    ud = os.path.join(tmp, "SM WoT Assistant")
    os.makedirs(ud, exist_ok=True)
    for fn in DEFAULT_FILES:
        src = os.path.join(ROOT, fn)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(ud, fn))
    open(os.path.join(ud, "verified.marker"), "w").close()
    # setup_ui (зі створенням StatsAI) у нормальному шляху відкладений у
    # root.after(120) — без mainloop він ніколи не спрацьовує. Гілка
    # disable_startup_splash (main.py:314) робить _start_startup_checks
    # синхронно в __init__, тому смоук отримує повний UI без таймерів.
    settings_path = os.path.join(ud, "settings.json")
    try:
        with open(settings_path, encoding="utf-8") as f:
            settings = json.load(f)
    except Exception:  # noqa: BLE001
        settings = {}
    settings["disable_startup_splash"] = True
    with open(settings_path, "w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)

    script = os.path.join(tempfile.gettempdir(), "sm_wot_6_tk_smoke.py")
    venv_py = os.path.join(ROOT, ".venv-1", "Scripts", "python.exe")
    runner = venv_py if os.path.isfile(venv_py) else sys.executable
    try:
        with open(script, "w", encoding="utf-8") as f:
            f.write(SMOKE6_SCRIPT)
        env = dict(os.environ, APPDATA=tmp)
        r = subprocess.run(
            [runner, script, ROOT],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=240, cwd=ROOT, env=env,
        )
        out = (r.stdout or "") + (r.stderr or "")
        line = next((ln for ln in out.splitlines()
                     if ln.startswith("SMOKE6_RESULT:")), None)
        check("TK smoke: produced result", line is not None, out[-4000:])
        if not line:
            return
        data = json.loads(line[len("SMOKE6_RESULT:"):])
        for name in ("filtered_default", "collect_tank_data",
                     "tk_detail_rendered", "tth_rows", "tiles_json",
                     "tiles_search_tag", "detail_json_keys",
                     "detail_tth_nonempty", "tth_icon_on_disk",
                     "const_lengths", "tiles_empty", "glyphs_const"):
            entry = data.get(name) or {}
            check(f"TK smoke: {name}", entry.get("ok") is True,
                  str(entry.get("detail")))
    finally:
        try:
            if os.path.isfile(script):
                os.remove(script)
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    print("GATE 6: SETUP view (tiles + filters + detail)")
    section_static()
    section_live_http()
    section_live_js_ui()
    section_tk_smoke()
    npass = sum(1 for _, o, _ in RESULTS if o)
    nfail = sum(1 for _, o, _ in RESULTS if not o)
    print(f"\n== RESULT: {npass} PASS, {nfail} FAIL, {len(SKIPS)} SKIP ==")
    for name, okv, detail in RESULTS:
        if not okv:
            print(f"  FAIL: {name} | {detail}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
