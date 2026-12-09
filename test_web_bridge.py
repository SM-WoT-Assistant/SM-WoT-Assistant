# test_web_bridge.py
"""Gate 2 for the web bridge — docs/web-ui-migration.md (Етап 2).

A. static: ast-parse of every touched file + hook assertions
B. baseline: scheme-file stats (map_drawings sha + counters, saved_schemes
   elements) BEFORE the app run — D3 losslessness invariant
C. isolated SSE: real Bridge over a fake app (hello + emit delivery + /api/state)
D. live: spawn `python -u main.py --web --web-port=8790` and curl every endpoint
E. after: kill the app tree, dev_pid.txt removed, port free, scheme stats
   byte/deep-identical to baseline; git-status delta reported (F)

Run:  .venv-1\\Scripts\\python.exe test_web_bridge.py
Exit 0 = gate passed.
"""
import ast
import ctypes
import ctypes.wintypes as wt
import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from collections import Counter
from typing import Any

# Windows console defaults to cp1251 — app log tails contain glyphs (→ etc.)
# that crash print(); mirror shells.py: print everything, never raise on encoding.
for _stream in (sys.stdout, sys.stderr):
    _reconf = getattr(_stream, "reconfigure", None)
    if callable(_reconf):
        _reconf(encoding="utf-8", errors="replace")

import requests

import config

BASE = os.path.dirname(os.path.abspath(__file__))
LIVE_PORT = 8790
SSE_PORT = 8791
BASE_URL = f"http://127.0.0.1:{LIVE_PORT}"
SSE_URL = f"http://127.0.0.1:{SSE_PORT}"
APP_TITLE = f"SM WoT Assistant v{config.load_version()}"
SPAWN_WAIT_S = 60
PNG_MAGIC = b"\x89PNG"
TTF_MAGIC = b"\x00\x01\x00\x00"

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    line = ("PASS " if ok else "FAIL ") + name
    if detail:
        line += f"  [{detail}]" if not ok else f"  ({detail})"
    print(line, flush=True)


def GET(path, timeout=15) -> Any:
    """requests.get against the live bridge; returns Response or Exception
    (pyright: Any — attribute access is guarded by st()/err() at each call)."""
    try:
        return requests.get(BASE_URL + path, timeout=timeout)
    except requests.RequestException as e:
        return e


def st(r):
    return r.status_code if hasattr(r, "status_code") else -1


def err(r):
    return str(r) if isinstance(r, Exception) else ""


def clen(r):
    try:
        return len(r.content)
    except Exception:
        return -1


def json_of(r):
    try:
        return r.json()
    except Exception:
        return {}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --------------------------------------------------------------------------
# scheme stats (D3 baseline)
# --------------------------------------------------------------------------
def drawings_stats(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    hist = Counter()
    total = no_norm = no_coords = 0
    for els in data.values():
        for e in els:
            total += 1
            hist[str(e.get("type", "?"))] += 1
            if e.get("norm") != "img":
                no_norm += 1
            # coords contract (verified from data 15.11.2026): text = [x, y] (2),
            # arrow/marker = 4, brush = flat polyline (even, >= 8) — all >= 2
            if not isinstance(e.get("coords"), (list, tuple)) or len(e.get("coords")) < 2:
                no_coords += 1
    return {
        "sha": sha256(path),
        "maps": len(data),
        "total": total,
        "hist": dict(sorted(hist.items())),
        "noNorm": no_norm,
        "noCoords": no_coords,
        "_raw": data,
    }


def schemes_stats(path):
    with open(path, encoding="utf-8") as f:
        db = json.load(f)
    hist = Counter()
    total = 0
    elements_by_id = {}
    for did, s in db.items():
        if not isinstance(s, dict):
            continue
        els = s.get("elements") or []
        elements_by_id[did] = els
        for e in els:
            total += 1
            hist[str(e.get("type", "?"))] += 1
    return {
        "count": len(db),
        "total": total,
        "hist": dict(sorted(hist.items())),
        "elements_by_id": elements_by_id,
    }


def load_maps_json():
    with open(os.path.join(config.BASE_DIR, "extracted_maps",
                           "map_dictionary.json"), encoding="utf-8") as f:
        map_dict = json.load(f)
    with open(os.path.join(config.BASE_DIR, "extracted_maps",
                           "map_data.json"), encoding="utf-8") as f:
        map_data = json.load(f)
    return map_dict, map_data


# --------------------------------------------------------------------------
# window / process helpers (unfiltered enumerate + exact title, #2145)
# --------------------------------------------------------------------------
def find_app_pids():
    user32 = ctypes.windll.user32
    pids = []
    cb_type = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def cb(hwnd, _):
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        if buf.value == APP_TITLE:
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pids.append(pid.value)
        return True

    user32.EnumWindows(cb_type(cb), 0)
    return sorted(set(pids))


def instance_mutex_held():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    SYNCHRONIZE = 0x00100000
    h = k32.OpenMutexW(SYNCHRONIZE, False, "SM_WoT_Assistant_SingleInstance")
    if h:
        k32.CloseHandle(h)
        return True
    return False


def kill_app_windows():
    killed = []
    for pid in find_app_pids():
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                       capture_output=True)
        killed.append(pid)
    return killed


def port_free(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.5)
    try:
        return s.connect_ex(("127.0.0.1", port)) != 0
    finally:
        s.close()


def git_status():
    r = subprocess.run(["git", "status", "--porcelain"], capture_output=True,
                       text=True, cwd=BASE)
    return set(r.stdout.splitlines())


def pick_ids(drawings, map_dict, map_data):
    png_dir = os.path.join(config.BASE_DIR, "extracted_maps")
    draw_map = next(
        (m for m in drawings
         if drawings[m] and m in map_dict
         and os.path.isfile(os.path.join(png_dir, f"{m}.png"))),
        None)
    plain_map = next(
        (m for m in map_dict
         if m in map_data
         and os.path.isfile(os.path.join(png_dir, f"{m}.png"))),
        None)
    return draw_map, plain_map


# --------------------------------------------------------------------------
# A. static checks
# --------------------------------------------------------------------------
def section_static():
    print("== A. static ==")
    files = ["web_bridge.py", "main.py", "ui_manager.py", "map_manager.py", "painter.py"]
    src = {}
    for f in files:
        try:
            src[f] = io.open(os.path.join(BASE, f), encoding="utf-8").read()
            ast.parse(src[f])
            check(f"ast {f}", True)
        except Exception as e:
            check(f"ast {f}", False, str(e))
            return
    checks = [
        ("main: import web_bridge", "import web_bridge" in src["main.py"]),
        ("main: stop() first in quit_app",
         "def quit_app(self):\n        self._quitting = True\n"
         "        if self._web_mode:\n"
         "            self._terminate_web_shell()\n"
         "        web_bridge.stop()" in src["main.py"]),
        ("main: --web start hook", "web_bridge.start(app, port=_web_port)" in src["main.py"]),
        ("main: emit battle_countdown", 'web_bridge.emit("battle_countdown"' in src["main.py"]),
        ("main: emit battle_start", 'web_bridge.emit("battle_start"' in src["main.py"]),
        ("main: emit battle_end", 'web_bridge.emit("battle_end"' in src["main.py"]),
        ("ui: import web_bridge", "import web_bridge" in src["ui_manager.py"]),
        ("ui: emit view in show_view", 'web_bridge.emit("view"' in src["ui_manager.py"]),
        ("map_manager: build_map_list defined",
         "def build_map_list(self, ui_mode):" in src["map_manager.py"]),
        ("map_manager: load_map_list delegates",
         "self.build_map_list(ui_mode)" in src["map_manager.py"]),
        ("painter: collect_visible defined",
         "def collect_visible(self, map_id):" in src["painter.py"]),
        ("painter: redraw uses collect_visible",
         "visible, group_scheme_els = self.collect_visible(map_id)" in src["painter.py"]),
    ]
    mm_tail = src["map_manager.py"].split("def build_map_list")[1]
    widgets = [w for w in ("map_selector", "map_var", "on_map_select",
                           "show_main_splash") if w in mm_tail]
    checks.append(("map_manager: build_map_list widget-free", not widgets))
    pt_tail = src["painter.py"].split("def redraw")[1]
    checks.append(("painter: no duplicated group filter in redraw",
                   "_group_schemes.values()" not in pt_tail))
    for name, ok in checks:
        check(name, ok)


# --------------------------------------------------------------------------
# B. baseline before
# --------------------------------------------------------------------------
def section_baseline():
    print("== B. baseline ==")
    d = drawings_stats(config.DRAWINGS_FILE)
    s = schemes_stats(config.SCHEMES_FILE)
    check("baseline: map_drawings readable", d["maps"] > 0,
          f"maps={d['maps']} total={d['total']} hist={d['hist']}")
    check("baseline: saved_schemes readable", s["count"] > 0,
          f"schemes={s['count']} total={s['total']}")
    check("baseline: norm/coords clean", d["noNorm"] == 0 and d["noCoords"] == 0,
          f"noNorm={d['noNorm']} noCoords={d['noCoords']}")
    doc = {"maps": 43, "total": 2803, "hist": {"arrow": 422, "brush": 184,
                                               "marker": 1, "text": 2196}}
    match = (d["maps"] == doc["maps"] and d["total"] == doc["total"]
             and d["hist"] == doc["hist"] and s["count"] == 43
             and s["total"] == 2803)
    if not match:
        print(f"WARN baseline differs from docs (drawings {d['maps']}/{doc['maps']} maps, "
              f"{d['total']}/{doc['total']} els; schemes {s['count']}/43, "
              f"{s['total']}/2803) — before/after equality below is the hard gate",
              flush=True)
    return d, s


# --------------------------------------------------------------------------
# C. isolated SSE + state over a fake app
# --------------------------------------------------------------------------
class _FakeVar:
    def __init__(self, v):
        self._v = v

    def get(self):
        return self._v


class _FakeApp:
    def __init__(self):
        self.selected_battle_mode = _FakeVar("Standard")
        self.selected_classes = {k: _FakeVar(True)
                                 for k in ("LT", "MT", "HT", "TD", "SPG")}
        self.active_view = "maps"
        self.current_map_eng = None
        self.mode = "edit"
        self.active_group_id = "public"

    def safe_execute(self, fn):
        fn()


def _sse_next(gen, wanted, timeout=20.0):
    """Read SSE frames until the frame with event name `wanted`.

    Формат з 03.12.2026 (фікс Ctrl+Z): 'event: <name>' + 'data: <payload>'.
    Дані — голий payload (без конверта); ключ 'event' додається з рядка
    'event:' для сумісності перевірок.
    """
    got = []
    ev_name = "message"
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            line = next(gen)
        except StopIteration:
            break
        except requests.RequestException:
            break
        if isinstance(line, bytes):
            line = line.decode("utf-8", "replace")
        if not line or line.startswith(":") or line.startswith("retry:"):
            continue
        if line.startswith("event:"):
            ev_name = line[6:].strip()
            continue
        if line.startswith("data:"):
            try:
                evt = json.loads(line[5:].strip())
            except ValueError:
                continue
            if not isinstance(evt, dict):
                evt = {"data": evt}
            evt.setdefault("event", ev_name)
            got.append(evt)
            if evt.get("event") == wanted:
                break
    return got


def section_sse_isolated():
    print("== C. isolated SSE (fake app) ==")
    import web_bridge
    if not port_free(SSE_PORT):
        check("sse: port free", False, f"port {SSE_PORT} busy")
        return
    ok = web_bridge.start(_FakeApp(), port=SSE_PORT)
    check("sse: bridge start", ok)
    if not ok:
        return
    try:
        r = requests.get(f"{SSE_URL}/events", stream=True, timeout=(5, 20))
        with r:
            check("sse: /events 200", st(r) == 200)
            check("sse: content-type",
                  "text/event-stream" in r.headers.get("Content-Type", ""))
            gen = r.iter_lines()
            hello = next((e for e in _sse_next(gen, "hello")
                          if e.get("event") == "hello"), None)
            check("sse: hello event", hello is not None, json.dumps(hello))
            web_bridge.emit("view", {"name": "maps"})
            view = next((e for e in _sse_next(gen, "view")
                         if e.get("event") == "view"), None)
            # data — голий payload (03.12.2026): {"name": "maps"}
            check("sse: emit->deliver",
                  bool(view) and view.get("name") == "maps",
                  json.dumps(view))
        r2 = requests.get(f"{SSE_URL}/api/state", timeout=10)
        body = json_of(r2)
        check("state via fake app", st(r2) == 200
              and body.get("battle_mode") == "Standard"
              and body.get("view") == "maps"
              and len(body.get("classes", {})) == 5,
              json.dumps(body)[:200])
        check("sse: double start refused",
              web_bridge.start(_FakeApp(), port=SSE_PORT) is False)
    finally:
        web_bridge.stop()
    check("sse: stopped", web_bridge.is_running() is False)
    check("sse: port released", port_free(SSE_PORT))


# --------------------------------------------------------------------------
# D. live app
# --------------------------------------------------------------------------
def section_live(drawings, map_dict, map_data, before_s):
    print("== D. live app ==")
    if instance_mutex_held() or find_app_pids():
        check("live: no pre-existing instance", False,
              "app already running — close it first")
        return None
    if not port_free(LIVE_PORT):
        check("live: port free", False, f"port {LIVE_PORT} busy")
        return None
    check("live: pre-flight clean", True)

    out_f = tempfile.NamedTemporaryFile(prefix="smwot_web_test_",
                                        suffix=".log", delete=False)
    out_f.close()
    log = open(out_f.name, "w", encoding="utf-8", errors="replace")
    proc = subprocess.Popen(
        [sys.executable, "-u", "main.py", "--web", f"--web-port={LIVE_PORT}"],
        cwd=BASE, stdout=log, stderr=subprocess.STDOUT)
    print(f"live: spawned pid={proc.pid}, log={out_f.name}", flush=True)

    state = None
    deadline = time.time() + SPAWN_WAIT_S
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        r = GET("/api/state", timeout=2)
        if st(r) == 200:
            state = json_of(r)
            break
        time.sleep(0.5)
    if state is None:
        try:
            log.flush()
        except Exception:
            pass
        tail = io.open(out_f.name, encoding="utf-8", errors="replace").read()[-2000:]
        check("live: bridge up", False,
              f"no /api/state in {SPAWN_WAIT_S}s; rc={proc.poll()} tail={tail!r}")
        kill_app_windows()
        try:
            proc.kill()
        except Exception:
            pass
        return None
    check("live: bridge up", True,
          f"pid={state.get('pid')} version={state.get('version')}")

    draw_map, plain_map = pick_ids(drawings, map_dict, map_data)

    # /api/state
    need_keys = {"version", "pid", "view", "map", "mode", "group",
                 "identity", "battle_mode", "classes"}
    check("state: keys", need_keys.issubset(state.keys()),
          f"missing={sorted(need_keys - set(state))}")
    check("state: classes", len(state.get("classes", {})) == 5)
    check("state: identity shape",
          isinstance(state.get("identity"), dict)
          and {"registered", "connected", "nickname"} <= set(state.get("identity", {})))

    # /api/maps
    r = GET("/api/maps", timeout=30)
    maps = json_of(r)
    entries = maps.get("maps", [])
    ids = [m.get("id") for m in entries]
    check("maps: 200 + data", st(r) == 200 and len(entries) >= 10,
          f"count={len(entries)} mode={maps.get('battle_mode')} {err(r)}")
    check("maps: unique ids, no type/, names present",
          len(ids) == len(set(ids))
          and not any(i.startswith("type/") for i in ids)
          and all(m.get("name") for m in entries))
    check("maps: subset of dictionary", set(ids) <= set(map_dict.keys()))

    # /api/map_image + traversal
    if plain_map:
        r = GET(f"/api/map_image/{plain_map}")
        check("map_image: PNG", st(r) == 200 and r.content[:4] == PNG_MAGIC,
              f"map={plain_map} len={clen(r)} {err(r)}")
        r = GET("/api/map_image/..%2F..%2Fsettings.json", timeout=10)
        check("map_image: traversal blocked", st(r) in (400, 404),
              f"status={st(r)} {err(r)}")
        r = GET(f"/api/map_data/{plain_map}")
        check("map_data: entry", st(r) == 200 and len(json_of(r)) > 0,
              f"map={plain_map} {err(r)}")
    else:
        check("map_image: PNG", False, "no usable map id found")
        check("map_data: entry", False, "no usable map id found")

    # /api/schemes vs direct read (same source of truth as the UI)
    import tactics_manager
    direct_std = tactics_manager.list_schemes_from_db(config.SCHEMES_FILE,
                                                       mode="Standard")
    r = GET("/api/schemes?mode=Standard")
    js = json_of(r)
    check("schemes: mode=Standard equals direct read",
          st(r) == 200 and js.get("count") == len(direct_std),
          f"api={js.get('count')} direct={len(direct_std)} {err(r)}")
    check("schemes: count equals baseline", js.get("count") == before_s["count"],
          f"api={js.get('count')} baseline={before_s['count']}")
    if draw_map:
        r = GET(f"/api/schemes?map_id={draw_map}")
        js = json_of(r)
        subset = [s for s in direct_std if s.get("map_id") == draw_map]
        check("schemes: map filter equals direct",
              st(r) == 200 and js.get("count") == len(subset)
              and all(s.get("map_id") == draw_map for s in js.get("schemes", [])),
              f"api={js.get('count')} direct={len(subset)} map={draw_map}")
        check("schemes: element counts exposed",
              all(isinstance(s.get("elements_count"), int)
                  for s in js.get("schemes", [])))

    # /api/paint/display_list vs raw element chain (replicates collect_visible)
    if draw_map:
        r = GET("/api/paint/display_list?map_id=" + draw_map, timeout=30)
        dl = json_of(r)
        els = drawings[draw_map]
        public_els = [e for e in els
                      if not e.get("_source") or e.get("_source") == "public"]
        local = dl.get("local", []) if isinstance(dl.get("local"), list) else []
        group = dl.get("group", []) if isinstance(dl.get("group"), list) else []
        default_filters = (state.get("battle_mode") == "Standard"
                           and all(state.get("classes", {}).values()))
        ok_counts = (st(r) == 200
                     and len(local) <= len(public_els)
                     and dl.get("counts", {}).get("local") == len(local)
                     and dl.get("counts", {}).get("group") == len(group))
        if default_filters:
            ok_counts = ok_counts and len(local) == len(public_els)
        check("display_list: counts", ok_counts,
              f"local={len(local)} public_raw={len(public_els)} group={len(group)} "
              f"mode={state.get('battle_mode')} {err(r)}")
        if local:
            e0 = local[0]
            # coords >= 2 (text = [x,y], others longer — verified from data)
            check("display_list: element shape",
                  e0.get("norm") == "img"
                  and isinstance(e0.get("coords"), (list, tuple))
                  and len(e0.get("coords")) >= 2
                  and e0.get("type") in ("marker", "arrow", "brush", "text"),
                  json.dumps({k: e0.get(k) for k in ("type", "norm")}))
        else:
            check("display_list: element shape", not default_filters,
                  "no visible elements under default filters")
    r = GET("/api/paint/display_list", timeout=15)
    check("display_list: no-args 200",
          st(r) == 200
          and {"map_id", "local", "group", "counts"} <= set(json_of(r).keys()),
          err(r))

    # /api/icons + traversal
    icon_rel = None
    icons_root = os.path.join(config.BASE_DIR, "extracted_icons")
    for root, _dirs, files in os.walk(icons_root):
        for fn in files:
            if fn.lower().endswith(".png"):
                icon_rel = os.path.relpath(os.path.join(root, fn), icons_root)
                break
        if icon_rel:
            break
    if icon_rel:
        url_rel = "/".join(p.replace("\\", "/") for p in icon_rel.split(os.sep))
        r = GET(f"/api/icons/{url_rel}")
        check("icons: png", st(r) == 200 and r.content[:4] == PNG_MAGIC,
              f"{url_rel} {err(r)}")
    else:
        check("icons: png", False, "no icon file found on disk")
    r = GET("/api/icons/..%2F..%2Fconfig.py", timeout=10)
    check("icons: traversal blocked", st(r) in (400, 404), f"status={st(r)} {err(r)}")
    r = GET("/api/icons/C:/Windows/win.ini", timeout=10)
    check("icons: absolute path blocked", st(r) in (400, 404),
          f"status={st(r)} {err(r)}")

    # /api/font
    r = GET("/api/font/xvmsymbol.ttf")
    check("font: xvmsymbol", st(r) == 200 and r.content[:4] == TTF_MAGIC,
          f"len={clen(r)} {err(r)}")
    r = GET("/api/font/evil.ttf", timeout=10)
    check("font: whitelist only", st(r) == 404, f"status={st(r)}")

    # root index (Stage 3: serves the app page; JSON fallback if web_ui absent)
    r = GET("/", timeout=10)
    body = r.text if st(r) == 200 else ""
    check("index: serves app page", st(r) == 200
          and 'id="app"' in body and 'id="palette"' in body,
          f"status={st(r)} len={clen(r)} {err(r)}")
    r = GET("/css/app.css", timeout=10)
    check("static: css served", st(r) == 200 and "--acc" in (r.text if st(r) == 200 else ""),
          f"status={st(r)} {err(r)}")
    r = GET("/js/app.js", timeout=10)
    check("static: js served", st(r) == 200 and "loadState" in (r.text if st(r) == 200 else ""),
          f"status={st(r)} {err(r)}")

    # live SSE hello
    try:
        rr = requests.get(f"{BASE_URL}/events", stream=True, timeout=(5, 15))
        with rr:
            hello = next((e for e in _sse_next(rr.iter_lines(), "hello", timeout=10)
                          if e.get("event") == "hello"), None)
            check("live: SSE hello", bool(hello) and hello.get("pid", 0) > 0,
                  json.dumps(hello))
    except Exception as e:
        check("live: SSE hello", False, str(e))

    return proc, out_f.name


# --------------------------------------------------------------------------
# E. after
# --------------------------------------------------------------------------
def section_after(before_d, before_s, log_path):
    print("== E. after ==")
    killed = kill_app_windows()
    if log_path:
        time.sleep(0.5)
        tail = io.open(log_path, encoding="utf-8", errors="replace").read()[-700:]
        print("app log tail: " + tail.replace("\n", " | "), flush=True)
    time.sleep(1.0)
    survivors = find_app_pids()
    check("cleanup: no app windows", not survivors, f"killed={killed}")
    check("cleanup: port released", port_free(LIVE_PORT))

    dev_pid = os.path.join(config.USER_DATA_DIR, "dev_pid.txt")
    if os.path.isfile(dev_pid):
        try:
            os.remove(dev_pid)
        except OSError:
            pass
    check("cleanup: dev_pid.txt gone", not os.path.isfile(dev_pid))

    after_d = drawings_stats(config.DRAWINGS_FILE)
    after_s = schemes_stats(config.SCHEMES_FILE)
    check("D3: map_drawings sha identical", after_d["sha"] == before_d["sha"],
          f"{before_d['sha'][:12]} -> {after_d['sha'][:12]}")
    check("D3: map_drawings counters identical",
          (after_d["maps"], after_d["total"], after_d["hist"],
           after_d["noNorm"], after_d["noCoords"]) ==
          (before_d["maps"], before_d["total"], before_d["hist"],
           before_d["noNorm"], before_d["noCoords"]),
          f"maps={after_d['maps']} total={after_d['total']}")
    check("D3: saved_schemes elements deep-identical",
          after_s["elements_by_id"] == before_s["elements_by_id"],
          f"schemes={after_s['count']} total={after_s['total']}")
    check("D3: saved_schemes counters identical",
          (after_s["count"], after_s["total"], after_s["hist"]) ==
          (before_s["count"], before_s["total"], before_s["hist"]))


def section_git(before_git):
    print("== F. git status delta (informational) ==")
    now = git_status()
    new = sorted(now - before_git)
    if new:
        print("NEW dirty since test start:", flush=True)
        for line in new:
            print("  " + line, flush=True)
    else:
        print("no new dirty entries", flush=True)


# --------------------------------------------------------------------------
def main():
    os.chdir(BASE)
    for f in ("web_bridge.py", "main.py", "ui_manager.py", "map_manager.py",
              "painter.py"):
        if not os.path.isfile(f):
            print(f"FAIL: run from project root (missing {f})")
            return 2

    before_git = git_status()
    section_static()
    before_d, before_s = section_baseline()
    proc = None
    log_path = None
    try:
        section_sse_isolated()
        map_dict, map_data = load_maps_json()
        result = section_live(before_d["_raw"], map_dict, map_data, before_s)
        if result:
            proc, log_path = result
    finally:
        kill_app_windows()
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
                proc.wait(timeout=10)
            except Exception:
                pass
    section_after(before_d, before_s, log_path)
    section_git(before_git)

    fails = [n for n, ok in RESULTS if not ok]
    print("\n== GATE 2 RESULT ==")
    if fails:
        print(f"FAILED ({len(fails)}/{len(RESULTS)}):")
        for n in fails:
            print("  - " + n)
        return 1
    print(f"ALL PASS ({len(RESULTS)} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
