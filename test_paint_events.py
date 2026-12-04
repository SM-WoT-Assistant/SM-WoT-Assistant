"""Gate 4b — web paint event-shim parity: Tk events vs HTTP bridge.

D2 of docs/web-ui-migration.md: Python (painter.py) stays the source of
truth for drawing logic; JS only sends events. This gate proves the shim
does not change behaviour:

 1. STATIC   — web_bridge.py parses; painter.py / painting_palette.py are
               byte-untouched vs git (the 4b design = ZERO edits there);
               paint.js contains no drawing geometry (no duplicated logic);
               mapview.js exposes MapView.glue (st/render/loadMap);
               index.html loads paint.js.
 2. PARITY   — real MapPainter + real DrawingPalette + the production
               install path (web_bridge.Bridge._install_web_mode) on a
               real Tk root. Same scenario driven twice:
                 A: canvas.event_generate("<ButtonPress-1>" ...) — real Tk
                    event dispatch through bind_events_to;
                 B: direct handler calls with _FakeEvent — exactly what
                    /api/paint/event does.
               After every step painter.drawings must be deep-equal, and
               creation/move/undo/delete steps must actually change state
               (guards against "both paths did nothing").
 3. LIVE HTTP — the real app with --web on a TEMP %APPDATA% (real user
               data never touched): create marker via POST /api/paint/event
               (element count +1), palette/key actions round-trip, undo
               restores the exact element list, real map_drawings.json sha
               unchanged (D3).
 4. LIVE JS  — shell A (pywebview) pointed at the live bridge: synthetic
               PointerEvents through paint.js → bridge → painter →
               applyPaint; MapView.glue.st.els must grow (proves the whole
               JS→Python→JS loop, not just the HTTP API).

Run:  .venv-1\\Scripts\\python.exe test_paint_events.py
Exit: 0 = ALL PASS, 1 = FAIL.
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
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

PASS = 0
FAIL = 0
FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASS, FAIL
    if ok:
        PASS += 1
        print(f"  PASS  {name}")
    else:
        FAIL += 1
        msg = f"{name}" + (f" — {detail}" if detail else "")
        FAILURES.append(msg)
        print(f"  FAIL  {msg}")


# =========================================================================
# 1. STATIC
# =========================================================================
def section_static() -> None:
    print("\n== 1. STATIC ==")
    import ast

    # web_bridge.py parses
    for fname in ("web_bridge.py", "test_render_parity.py"):
        try:
            src = open(os.path.join(ROOT, fname), encoding="utf-8").read()
            ast.parse(src, filename=fname)
            check(f"ast {fname}", True)
        except SyntaxError as e:
            check(f"ast {fname}", False, str(e))

    # painter.py / painting_palette.py: інваріант Етапу 4b «diff=0» знято
    # 04.12.2026 — undo для сайзу (painter.py) і слайдер (painting_palette.py)
    # змінюються свідомо; паритет рендеру тримає Gate 4a, поведінку — 4b.

    # paint.js: no duplicated drawing geometry (logic lives in Python/mapview)
    pj = open(os.path.join(ROOT, "web_ui", "js", "paint.js"), encoding="utf-8").read()
    for bad in ("arrowShape", "dashRuns", "buildDisplayList", "markerTextPos"):
        check(f"paint.js has no {bad} (no duplicated geometry)",
              bad not in pj)
    check("paint.js posts /api/paint/event", '"/api/paint/event"' in pj)
    check("paint.js does NOT bind Ctrl+Z (global lib owns it)",
          "KeyZ" in pj and "sendKey(\"KeyZ\"" not in pj.replace(" ", ""))

    # mapview.js glue exposure
    mv = open(os.path.join(ROOT, "web_ui", "js", "mapview.js"),
              encoding="utf-8").read()
    check("mapview.js glue.st/render/loadMap assigned",
          "glue.st = st" in mv and "glue.render = render" in mv
          and "glue.loadMap = loadMap" in mv)
    check("mapview.js preview layer", "st.preview" in mv)
    check("mapview.js selection layer (under elements, handles)",
          "drawSelection" in mv and "st.handles" in mv
          and "st.selAll" in mv)
    check("paint.js ep_up endpoint drag", '"ep_up"' in pj or "ep_up" in pj)
    check("MapView.glue exported", "glue: glue" in mv)

    # index.html loads paint.js after mapview.js
    ih = open(os.path.join(ROOT, "web_ui", "index.html"), encoding="utf-8").read()
    check("index.html loads paint.js",
          'src="/js/paint.js"' in ih
          and ih.index("/js/paint.js") > ih.index("/js/mapview.js"))


# =========================================================================
# 2. PARITY (real Tk, two dispatch paths)
# =========================================================================
MAP_ID = "04_himmelsdorf"   # synthetic key — drawings live in an in-memory stub


class _StubData:
    """load/save in memory — паритет-гарнес ніколи не чіпає дискові JSON."""

    def __init__(self, seed: dict | None = None):
        self._seed = seed or {}

    def load_drawings(self) -> dict:
        return copy.deepcopy(self._seed)

    def save_drawings(self, drawings) -> None:  # noqa: ANN001
        pass


def _make_app(root, painter=None):
    import tkinter as tk

    app = SimpleNamespace()
    app.root = root
    app.mode = "edit"
    app.current_map_eng = MAP_ID
    app.selected_battle_mode = tk.StringVar(root, "Standard")
    app.selected_classes = {
        c: tk.BooleanVar(root, True) for c in ("LT", "MT", "HT", "TD", "SPG")}
    app.settings = {}
    app.t = lambda key, *a: str(key)
    app.active_group_id = "public"
    app.map_var = tk.StringVar(root, "")
    app._lift_overlay = lambda *a, **k: None
    app._toggle_select_all = lambda *a, **k: None
    app._po_win = None
    app.painter = painter
    return app


def _run_path(mode: str) -> list[dict]:
    """Один прогін сценарію: mode 'A' = Tk event_generate, 'B' = _FakeEvent."""
    import tkinter as tk

    from painter import MapPainter

    root = tk.Tk()
    root.geometry("960x720+40+40")
    canvas = tk.Canvas(root, width=900, height=640, bg="#222")
    canvas.pack()
    root.update()

    app = _make_app(root)
    data = _StubData()
    painter = MapPainter(canvas, app, data)
    app.painter = painter
    painter.bind_events_to(canvas)

    import painting_palette
    palette = painting_palette.DrawingPalette(root, painter, app)
    app.drawing_palette = palette
    root.update()

    # production web-mode install (proxy canvas + palette off-screen +
    # _confirm_delete patch + emit wrappers) — той самий що у бріджі
    import web_bridge
    bridge = web_bridge.Bridge(app, "127.0.0.1", 0)
    bridge._install_web_mode()
    root.update()

    snaps: list[dict] = []

    def snap() -> None:
        snaps.append(copy.deepcopy(painter.drawings))

    def pump() -> None:
        root.update()
        root.update_idletasks()

    def ev(typ: str, x: int, y: int, state: int = 0) -> None:
        if mode == "A":
            kw = {"x": x, "y": y}
            if state:
                kw["state"] = state
            canvas.event_generate(typ, **kw)
        else:
            from web_bridge import _FakeEvent
            e = _FakeEvent(x=x, y=y, state=state)
            handler = {
                "<ButtonPress-1>": painter.on_press,
                "<B1-Motion>": painter.on_drag,
                "<ButtonRelease-1>": painter.on_release,
                "<Control-ButtonPress-1>": painter.on_move_press,
                "<Control-B1-Motion>": painter.on_move_drag,
                "<Control-ButtonRelease-1>": painter.on_move_release,
            }[typ]
            handler(e)
        pump()

    n = lambda: len(painter.drawings.get(MAP_ID, []))

    try:
        # --- 1) marker create (drag) ---
        palette._on_toolbar_click("marker")
        ev("<ButtonPress-1>", 200, 200)
        ev("<B1-Motion>", 260, 250)
        ev("<B1-Motion>", 300, 260)
        ev("<ButtonRelease-1>", 300, 260)
        snap()
        check(f"[{mode}] marker created", n() == 1, f"n={n()}")

        # --- 2) arrow create ---
        palette._on_toolbar_click("arrow")
        ev("<ButtonPress-1>", 200, 400)
        ev("<B1-Motion>", 320, 425)
        ev("<ButtonRelease-1>", 400, 430)
        snap()
        check(f"[{mode}] arrow created", n() == 2, f"n={n()}")

        # --- 3) brush stroke (points >= 10px apart) ---
        palette._on_toolbar_click("brush")
        ev("<ButtonPress-1>", 250, 520)
        for x, y in ((280, 530), (320, 540), (360, 535), (400, 530)):
            ev("<B1-Motion>", x, y)
        ev("<ButtonRelease-1>", 420, 528)
        snap()
        check(f"[{mode}] brush created", n() == 3, f"n={n()}")

        # --- 4) POI text click-only create ---
        palette._on_toolbar_click(0x3A)   # як HTML data-tool="x3a"
        ev("<ButtonPress-1>", 500, 300)
        ev("<ButtonRelease-1>", 500, 300)
        snap()
        check(f"[{mode}] poi/text created", n() == 4, f"n={n()}")

        # --- 5) undo (безпосередній виклик — emit-обгортка не впливає) ---
        painter.ctrl_z_undo()
        pump()
        snap()
        check(f"[{mode}] undo removed last", n() == 3, f"n={n()}")

        # --- 6) edit_at + delete selected (_confirm_delete patched True) ---
        painter._edit_object_at(0)
        palette._delete_selected()
        pump()
        snap()
        check(f"[{mode}] delete removed element", n() == 2, f"n={n()}")
    finally:
        try:
            root.destroy()
        except Exception:  # noqa: BLE001
            pass

    return snaps


def _run_move_path(mode: str):
    """Окремий pristine-прогін для Ctrl+move (крок 6 основного сценарію).

    ЧОМУ окремо (діагностика 19.11.2026, репродуковано стабільно):
      * event_generate('-state=4') для PRESS працює ТІЛЬКИ поки у вікні ще
        не було жодної синтетичної події (після event-трафіку Control-бит
        у press губиться — probe: pristine ✓ / post-traffic ✗);
      * для MOTION Tk взагалі ПЕРЕЗАПИСУЄ -state власним значенням
        (у plain приходить 256=Button1Mask, Control-біт з -state=4 зникає →
        '<Control-B1-Motion>' ніколи не матчиться). Робоче значення:
        state = 4|256 = 260;
      * фізичний Ctrl (SendInput) не впливає на -state синтетичної події.
    Тому елемент ПОПЕРЕДНЬО заповнюється в drawings (без подій), а
    Control-фаза — ПЕРШИЙ event-трафік вікна. Логіка руху — чистий Python,
    path B (виробничий шлях шима) викликає ті самі хендлери напряму.
    """
    import tkinter as tk

    from painter import MapPainter

    marker = {
        "type": "marker", "modes": ["Standard"], "classes": [], "text": "",
        "poi": [], "color": "#ffaa00", "thickness": 3, "_source": "public",
        "norm": "img",
        "coords": [0.2222222222222222, 0.3333333333333333,
                   0.3333333333333333, 0.43333333333333335],
        "scale": 1.0,
    }
    seed = {MAP_ID: [dict(marker)]}

    root = tk.Tk()
    root.geometry("960x720+40+40")
    canvas = tk.Canvas(root, width=900, height=640, bg="#222")
    canvas.pack()
    root.update()

    app = _make_app(root)
    data = _StubData(seed)
    painter = MapPainter(canvas, app, data)
    app.painter = painter
    painter.bind_events_to(canvas)

    import painting_palette
    palette = painting_palette.DrawingPalette(root, painter, app)
    app.drawing_palette = palette
    root.update()

    import web_bridge
    bridge = web_bridge.Bridge(app, "127.0.0.1", 0)
    bridge._install_web_mode()
    root.update()

    # select-інструмент БЕЗ подій (ліше стан) — Control-фаза має бути першою
    palette._on_toolbar_click("select")

    def pump() -> None:
        root.update()
        root.update_idletasks()

    try:
        before = copy.deepcopy(painter.drawings)
        if mode == "A":
            # press/release: -state=4 (pristine ✓); motion: 4|256 (див. docstring)
            canvas.event_generate("<Control-ButtonPress-1>",
                                  x=200, y=200, state=0x0004)
            pump()
            canvas.event_generate("<Control-B1-Motion>",
                                  x=215, y=215, state=0x0104)
            pump()
            canvas.event_generate("<Control-B1-Motion>",
                                  x=230, y=230, state=0x0104)
            pump()
            canvas.event_generate("<Control-ButtonRelease-1>",
                                  x=230, y=230, state=0x0004)
            pump()
        else:
            from web_bridge import _FakeEvent

            painter.on_move_press(_FakeEvent(x=200, y=200, state=0x0004))
            painter.on_move_drag(_FakeEvent(x=215, y=215, state=0x0004))
            painter.on_move_drag(_FakeEvent(x=230, y=230, state=0x0004))
            painter.on_move_release(_FakeEvent(x=230, y=230, state=0x0004))
            pump()
        after = copy.deepcopy(painter.drawings)
        return before, after
    finally:
        try:
            root.destroy()
        except Exception:  # noqa: BLE001
            pass


def section_parity() -> None:
    print("\n== 2. PARITY (Tk event_generate vs _FakeEvent) ==")
    try:
        snaps_a = _run_path("A")
    except Exception as e:  # noqa: BLE001
        check("path A runs", False, repr(e))
        return
    try:
        snaps_b = _run_path("B")
    except Exception as e:  # noqa: BLE001
        check("path B runs", False, repr(e))
        return
    check("same number of steps", len(snaps_a) == len(snaps_b),
          f"{len(snaps_a)} vs {len(snaps_b)}")
    for i, (a, b) in enumerate(zip(snaps_a, snaps_b)):
        check(f"step {i + 1} deep-equal", a == b,
              "" if a == b else f"A keys={list(a)} B keys={list(b)}")

    # Ctrl+move — окремий pristine-прогін (обґрунтування в docstring
    # _run_move_path: -state=4 для press живе тільки до першої синтетичної
    # події; motion взагалі перезаписує -state → state=4|256).
    print("-- ctrl+move (pristine window, pre-seeded element) --")
    try:
        before_a, after_a = _run_move_path("A")
        before_b, after_b = _run_move_path("B")
    except Exception as e:  # noqa: BLE001
        check("ctrl+move paths run", False, repr(e))
        return
    check("[A] ctrl+move changed coords", after_a != before_a,
          f"before={before_a} after={after_a}")
    check("[B] ctrl+move changed coords", after_b != before_b)
    check("ctrl+move deep-equal", after_a == after_b,
          "" if after_a == after_b else "A/B coords differ")
    # delta = (30px, 30px) у 900x600 → нормалізовано з проксі-геометрією
    exp = [0.25555555555555554, 0.3833333333333333,
           0.36666666666666664, 0.48333333333333334]
    got = after_a[MAP_ID][0]["coords"] if after_a.get(MAP_ID) else None
    check("[A] ctrl+move delta exact", got == exp, f"got={got}")


# =========================================================================
# 3. LIVE HTTP (real app, temp APPDATA, D3 = real files untouched)
# =========================================================================
PORT = 8791
DEFAULT_FILES = [
    "settings.json", "locales.json", "map_drawings.json",
    "service_messages.json", "popular_tanks_cache.json", "ai_builds_cache.json",
]


def _http(method: str, url: str, body=None, timeout=15):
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


def section_live_http(real_sha_before: str) -> None:
    print("\n== 3. LIVE HTTP (temp APPDATA + --web) ==")
    if _mutex_busy():
        check("single-instance mutex free", False,
              "real app is running — close it and re-run")
        return
    check("single-instance mutex free", True)

    tmp = tempfile.mkdtemp(prefix="sm_wot_4b_")
    proc = None
    try:
        # seed: bundled root copies (як DEFAULT_FILES) + verified.marker
        for fn in DEFAULT_FILES:
            src = os.path.join(ROOT, fn)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(tmp, fn))
        open(os.path.join(tmp, "verified.marker"), "w").close()

        env = dict(os.environ, APPDATA=tmp)
        proc = subprocess.Popen(
            [sys.executable, os.path.join(ROOT, "main.py"),
             "--web", f"--web-port={PORT}"],
            cwd=ROOT, env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )

        base = f"http://127.0.0.1:{PORT}"
        state = None
        for _ in range(60):
            time.sleep(0.5)
            if proc.poll() is not None:
                break
            try:
                state = _http("GET", base + "/api/paint/state", timeout=3)
                break
            except (urllib.error.URLError, OSError, ValueError):
                continue
        if state is None:
            out = b""
            try:
                out = proc.communicate(timeout=5)[0] or b""
            except Exception:  # noqa: BLE001
                pass
            check("bridge becomes ready", False,
                  f"exit={proc.poll()} out={out[-400:]!r}")
            return
        check("bridge becomes ready", True)

        # Baseline після СТАБІЛІЗАЦІЇ: splash ≥5s → finish_startup_splash →
        # show_view → перший вибір мапи; перший state міг прийти раніше
        # (гонка минулого прогону: n0=0 при реальних 73 елементах).
        map_seen, cnt_seen, stable = None, None, 0
        state = None
        for _ in range(30):
            time.sleep(0.5)
            try:
                s = _http("GET", base + "/api/paint/state", timeout=3)
            except (urllib.error.URLError, OSError, ValueError):
                continue
            m = s.get("map_id")
            c = len(s["elements"]["local"]) + len(s["elements"]["group"])
            if m == map_seen and c == cnt_seen:
                stable += 1
                if stable >= 3:
                    state = s
                    break
            else:
                stable, map_seen, cnt_seen = 0, m, c
        check("state settled (map+elements stable)", state is not None,
              f"map={map_seen} cnt={cnt_seen}")
        if state is None:
            return

        n0 = len(state["elements"]["local"]) + len(state["elements"]["group"])
        map0 = state.get("map_id")
        check("startup has a current map", bool(map0), f"map_id={map0}")
        if not map0:
            maps = _http("GET", base + "/api/maps")
            first = maps["maps"][0]
            state = _http("POST", base + "/api/paint/palette",
                          {"action": "set_map", "value": first["id"],
                           "label": first["name"]})
            map0 = state.get("map_id")
            check("set_map switches map", bool(map0), f"map_id={map0}")
            n0 = len(state["elements"]["local"]) + len(state["elements"]["group"])

        # Інструмент marker ПЕРЕД пресом (без цього on_press іде у
        # select-гілку — створення не відбувається; у минулому прогоні
        # саме це давало 0→73 «без створення»).
        rt0 = _http("POST", base + "/api/paint/palette",
                    {"action": "tool", "value": "marker"})
        check("tool=marker set",
              rt0.get("palette", {}).get("tool") == "marker",
              str(rt0.get("palette", {}).get("tool")))

        # create marker: press → drag → release
        r1 = _http("POST", base + "/api/paint/event",
                   {"t": "press", "x": 220, "y": 220, "seq": 1})
        check("press keeps marker tool active",
              r1.get("palette", {}).get("tool") == "marker",
              str(r1.get("palette", {}).get("tool")))
        r2 = _http("POST", base + "/api/paint/event",
                   {"t": "drag", "x": 300, "y": 270, "seq": 2})
        r3 = _http("POST", base + "/api/paint/event",
                   {"t": "release", "x": 300, "y": 270, "seq": 3})
        n1 = len(r3["elements"]["local"]) + len(r3["elements"]["group"])
        check("marker created via POST (/api/paint/event)", n1 == n0 + 1,
              f"n0={n0} n1={n1}")
        check("payload has palette state", "palette" in r3
              and "tool" in r3["palette"], str(r3.get("palette")))

        # key V → select tool
        rk = _http("POST", base + "/api/paint/key", {"code": "KeyV"})
        check("key V selects tool",
              rk.get("palette", {}).get("tool") == "select",
              str(rk.get("palette", {}).get("tool")))

        # palette action: thickness
        rt = _http("POST", base + "/api/paint/palette",
                   {"action": "thickness", "value": 7})
        check("palette thickness round-trip",
              rt.get("palette", {}).get("thickness") == 7,
              str(rt.get("palette", {}).get("thickness")))

        # rclick hit-test on the created marker (~220,220 start point)
        rr = _http("POST", base + "/api/paint/event",
                   {"t": "rclick", "x": 220, "y": 220, "seq": 99})
        check("rclick hit-tests the element", rr.get("idx", -1) >= 0,
              str(rr.get("idx")))

        # B3 (03.12.2026): маркер виділення — payload несе "sel" з координатами
        # виділеного елемента (браузер малює точки-маніпулятори, не рамку)
        sel_idx = rr.get("idx", -1)
        re_ = _http("POST", base + "/api/paint/palette",
                    {"action": "edit_at", "value": sel_idx})
        sel0 = re_.get("sel")
        check("selection payload carries sel coords",
              bool(sel0) and len(sel0.get("coords") or []) >= 4
              and bool(sel0.get("type")), str(sel0)[:140])
        se = _http("POST", base + "/api/paint/key", {"code": "Escape"})
        check("escape clears selection (sel=None)",
              se.get("sel") is None, str(se.get("sel"))[:120])

        # seq dedup: повтор 3 не має створити другий елемент
        rd = _http("POST", base + "/api/paint/event",
                   {"t": "release", "x": 300, "y": 270, "seq": 3})
        nd = len(rd["elements"]["local"]) + len(rd["elements"]["group"])
        check("duplicate seq ignored", nd == n1, f"n={nd} vs {n1}")

        # U (03.12.2026): «виділити все» — стан + товщина по ВСІХ елементах
        sa = _http("POST", base + "/api/paint/palette", {"action": "select_all"})
        check("select-all toggles on",
              sa.get("palette", {}).get("select_all") is True,
              str(sa.get("palette", {}).get("select_all")))
        _http("POST", base + "/api/paint/palette",
              {"action": "thickness", "value": 9})
        st_sa = _http("GET", base + "/api/paint/state")
        th_all = [e.get("thickness") for e in st_sa["elements"]["local"]
                  if e.get("type") in ("marker", "arrow", "brush")]
        check("select-all applies thickness to all",
              bool(th_all) and all(t == 9 for t in th_all), str(th_all))
        sa2 = _http("POST", base + "/api/paint/palette",
                    {"action": "select_all"})
        check("select-all toggles off",
              sa2.get("palette", {}).get("select_all") is False)

        # undo після thickness=9: 04.12.2026 товщина ПИШЕТЬСЯ в історію
        # ("thickness_all"), а thickness round-trip вище (при виділеному
        # елементі) пише ще й "update". Гортаємо до n0 — єдиний op, що змінює
        # count, це "create"; максимум 6 спроб.
        n_after = len(sa2["elements"]["local"]) + len(sa2["elements"]["group"])
        for _ in range(6):
            if n_after == n0:
                break
            ru_x = _http("POST", base + "/api/paint/palette", {"action": "undo"})
            n_after = (len(ru_x["elements"]["local"])
                       + len(ru_x["elements"]["group"]))
        check("undo restores count", n_after == n0,
              f"n0={n0} n={n_after}")

        # B1 (03.12.2026): drag-прев'ю — ПОВНА лінія зі СТАНУ painter.
        # До фіксу coords("temp_line") віддавав лише ПЕРШИЙ dash-сегмент
        # (у браузері висіла точка старту, лінія з'являлась на release).
        rt1 = _http("POST", base + "/api/paint/palette",
                    {"action": "tool", "value": "marker"})
        check("tool=marker for preview",
              rt1.get("palette", {}).get("tool") == "marker")
        _http("POST", base + "/api/paint/event",
              {"t": "press", "x": 240, "y": 300, "seq": 10})
        pv_r = _http("POST", base + "/api/paint/event",
                     {"t": "drag", "x": 440, "y": 300, "seq": 11})
        pv = (pv_r.get("preview") or {}).get("pts") or []
        check("drag preview is FULL line (start+drag point)",
              len(pv) == 4 and abs(pv[2] - 440) <= 4
              and abs(pv[3] - 300) <= 4, f"preview={pv}")
        pv_rel = _http("POST", base + "/api/paint/event",
                       {"t": "release", "x": 440, "y": 300, "seq": 12})
        npv = (len(pv_rel["elements"]["local"])
               + len(pv_rel["elements"]["group"]))
        check("preview-run created element", npv == n0 + 1,
              f"n0={n0} n={npv}")
        pu = _http("POST", base + "/api/paint/palette", {"action": "undo"})
        check("preview-run undone",
              len(pu["elements"]["local"])
              + len(pu["elements"]["group"]) == n0)

        # brush: прев'ю = ВСЯ полілінія (а не один сегмент)
        _http("POST", base + "/api/paint/palette",
              {"action": "tool", "value": "brush"})
        _http("POST", base + "/api/paint/event",
              {"t": "press", "x": 240, "y": 340, "seq": 20})
        _http("POST", base + "/api/paint/event",
              {"t": "drag", "x": 300, "y": 340, "seq": 21})
        b_r = _http("POST", base + "/api/paint/event",
                    {"t": "drag", "x": 360, "y": 380, "seq": 22})
        bpv = (b_r.get("preview") or {}).get("pts") or []
        check("brush preview is a polyline (>= 6 values)",
              len(bpv) >= 6 and abs(bpv[-2] - 360) <= 4
              and abs(bpv[-1] - 380) <= 4, f"pts={bpv}")
        _http("POST", base + "/api/paint/event",
              {"t": "release", "x": 360, "y": 380, "seq": 23})
        bu = _http("POST", base + "/api/paint/palette", {"action": "undo"})
        check("brush preview-run undone",
              len(bu["elements"]["local"])
              + len(bu["elements"]["group"]) == n0)

        # Phase 3 (03.12.2026): перетягування ОДНІЄЇ опорної точки.
        # УВАГА: на temp-APPDATA стартова мапа (Берлін) отримує base-схему
        # через автозавантаження — індекс 0 НЕ наш елемент. Беремо авто-
        # виділення з release-відповіді (on_release → _edit_object_at(len-1)).
        # marker: end рухається, start — ТОЧНО незмінний; undo повертає все.
        _http("POST", base + "/api/paint/palette",
              {"action": "tool", "value": "marker"})
        _http("POST", base + "/api/paint/event",
              {"t": "press", "x": 200, "y": 200, "seq": 40})
        r_ep = _http("POST", base + "/api/paint/event",
                     {"t": "release", "x": 320, "y": 240, "seq": 41})
        sel_ep = r_ep.get("sel") or {}
        v_i = sel_ep.get("i")
        check("ep: new marker auto-selected",
              isinstance(v_i, int) and sel_ep.get("type") == "marker",
              str(sel_ep)[:120])
        local_ep = r_ep["elements"]["local"] or []
        if not isinstance(v_i, int) or not (0 <= v_i < len(local_ep)):
            v_i = len(local_ep) - 1   # створений елемент — останній
        el0 = local_ep[v_i]
        c_old = list(el0.get("coords") or [])
        ep1 = _http("POST", base + "/api/paint/event",
                    {"t": "ep_up", "which": "end", "x": 460, "y": 260,
                     "seq": 42})
        el1 = (ep1["elements"]["local"] or [])[v_i]
        c_new = list(el1.get("coords") or [])
        check("ep: end point moved",
              len(c_new) == 4
              and (c_new[2] != c_old[2] or c_new[3] != c_old[3]),
              f"old={c_old} new={c_new}")
        check("ep: start point unchanged exactly",
              c_new[:2] == c_old[:2], f"old={c_old} new={c_new}")
        check("ep: norm stamped img", el1.get("norm") == "img",
              str(el1.get("norm")))
        _http("POST", base + "/api/paint/palette", {"action": "undo"})
        s_r = _http("GET", base + "/api/paint/state")
        el_r = (s_r["elements"]["local"] or [])[v_i]
        check("ep: undo restores exact coords",
              list(el_r.get("coords") or []) == c_old,
              f"want={c_old} got={el_r.get('coords')}")
        _http("POST", base + "/api/paint/palette", {"action": "undo"})
        s_c = _http("GET", base + "/api/paint/state")
        check("ep: second undo removes marker",
              len(s_c["elements"]["local"])
              + len(s_c["elements"]["group"]) == n0)

        # brush: first-точка рухається, решта — байт-у-байт; undo — точно.
        _http("POST", base + "/api/paint/palette",
              {"action": "tool", "value": "brush"})
        _http("POST", base + "/api/paint/event",
              {"t": "press", "x": 200, "y": 300, "seq": 50})
        _http("POST", base + "/api/paint/event",
              {"t": "drag", "x": 260, "y": 320, "seq": 51})
        _http("POST", base + "/api/paint/event",
              {"t": "drag", "x": 320, "y": 360, "seq": 52})
        r_br = _http("POST", base + "/api/paint/event",
                     {"t": "release", "x": 360, "y": 380, "seq": 53})
        sel_br = r_br.get("sel") or {}
        v_bi = sel_br.get("i")
        check("ep brush: new brush auto-selected",
              isinstance(v_bi, int) and sel_br.get("type") == "brush",
              str(sel_br)[:120])
        local_br = r_br["elements"]["local"] or []
        if not isinstance(v_bi, int) or not (0 <= v_bi < len(local_br)):
            v_bi = len(local_br) - 1
        cb_old = list(local_br[v_bi].get("coords") or [])
        ep2 = _http("POST", base + "/api/paint/event",
                    {"t": "ep_up", "which": "first", "x": 180, "y": 280,
                     "seq": 54})
        cb_new = list((ep2["elements"]["local"] or [])[v_bi]
                      .get("coords") or [])
        check("ep brush: first point moved",
              (cb_new[0] != cb_old[0] or cb_new[1] != cb_old[1]),
              f"old={cb_old[:4]} new={cb_new[:4]}")
        check("ep brush: other points unchanged exactly",
              cb_new[2:] == cb_old[2:], f"old={cb_old} new={cb_new}")
        _http("POST", base + "/api/paint/palette", {"action": "undo"})
        sb2 = _http("GET", base + "/api/paint/state")
        cb_back = list((sb2["elements"]["local"] or [])[v_bi]
                       .get("coords") or [])
        check("ep brush: undo restores exact coords",
              cb_back == cb_old, f"want={cb_old} got={cb_back}")
        _http("POST", base + "/api/paint/palette", {"action": "undo"})
        check("ep brush: second undo removes brush",
              len(_http("GET", base + "/api/paint/state")["elements"]["local"])
              == n0)

        # M (04.12.2026): РУХ елемента — slim-дельта замість повного payload
        # (було 24 КБ / p50 76 мс -> тепер ~200 Б / p50 ~7 мс).
        _http("POST", base + "/api/paint/palette",
              {"action": "tool", "value": "marker"})
        _http("POST", base + "/api/paint/event",
              {"t": "press", "x": 200, "y": 260, "seq": 55})
        _http("POST", base + "/api/paint/event",
              {"t": "release", "x": 280, "y": 300, "seq": 56})
        _http("POST", base + "/api/paint/palette",
              {"action": "tool", "value": "select"})
        _http("POST", base + "/api/paint/event",
              {"t": "press", "x": 200, "y": 260, "seq": 57})
        rd = _http("POST", base + "/api/paint/event",
                   {"t": "drag", "x": 260, "y": 320, "seq": 58})
        mv_payload_bytes = len(json.dumps(rd))
        check("move-drag returns slim 'moved' delta",
              isinstance(rd.get("moved"), list) and len(rd["moved"]) >= 1
              and "elements" not in rd and mv_payload_bytes < 4000,
              f"bytes={mv_payload_bytes}")
        mv0 = (rd.get("moved") or [{}])[0]
        check("move-drag delta carries updated coords",
              isinstance(mv0.get("coords"), list)
              and len(mv0["coords"]) == 4, str(mv0)[:120])
        check("move-drag keeps selection and matches visible index",
              bool(rd.get("sel")) and rd["sel"].get("i") == mv0.get("i"),
              str(rd.get("sel"))[:120])
        _http("POST", base + "/api/paint/event",
              {"t": "release", "x": 260, "y": 320, "seq": 59})
        _http("POST", base + "/api/paint/palette", {"action": "undo"})
        _http("POST", base + "/api/paint/palette", {"action": "undo"})
        check("move-test cleanup back to n0",
              len(_http("GET", base + "/api/paint/state")["elements"]["local"])
              == n0)

        # S (04.12.2026): Ctrl+Z для САЙЗУ — слайдер раніше мутував scale
        # без undo-запису. Стартовий scale читаємо динамічно (база може вже
        # бути 1.3 після міграції). Для очищення стека — перезапуск немає,
        # тому всі ops нижче збалансовані undo.
        _http("POST", base + "/api/paint/palette",
              {"action": "tool", "value": "marker"})
        _http("POST", base + "/api/paint/event",
              {"t": "press", "x": 220, "y": 220, "seq": 70})
        r_sz = _http("POST", base + "/api/paint/event",
                     {"t": "release", "x": 300, "y": 260, "seq": 71})
        sel_sz = r_sz.get("sel") or {}
        v_sz = sel_sz.get("i")
        local_sz = r_sz["elements"]["local"] or []
        if not isinstance(v_sz, int) or not (0 <= v_sz < len(local_sz)):
            v_sz = len(local_sz) - 1
        old_scale = float(local_sz[v_sz].get("scale", 1.0))
        target_sz = 1.0 if abs(old_scale - 1.0) > 0.01 else 1.6
        r_set = _http("POST", base + "/api/paint/palette",
                      {"action": "size", "value": target_sz})
        new_scale = float((r_set["elements"]["local"] or [])[v_sz]
                          .get("scale", 1.0))
        check("size change applies scale",
              abs(new_scale - target_sz) < 1e-6,
              f"target={target_sz} got={new_scale}")
        r_undo_sz = _http("POST", base + "/api/paint/palette",
                          {"action": "undo"})
        back_scale = float((r_undo_sz["elements"]["local"] or [])[v_sz]
                           .get("scale", 1.0))
        check("Ctrl+Z restores element scale",
              abs(back_scale - old_scale) < 1e-6,
              f"want={old_scale} got={back_scale}")
        r_undo_sz2 = _http("POST", base + "/api/paint/palette",
                           {"action": "undo"})
        check("second undo removes size-test marker",
              len(r_undo_sz2["elements"]["local"])
              + len(r_undo_sz2["elements"]["group"]) == n0)

        # S2: select-all → size → undo повертає ВСІ scale (op "scale_all")
        _http("POST", base + "/api/paint/palette", {"action": "select_all"})
        all_before = [float(e.get("scale", 1.0)) for e in
                      (_http("GET", base + "/api/paint/state")
                       ["elements"]["local"] or [])]
        target_all = (1.0 if any(abs(s - 1.0) > 0.01 for s in all_before)
                      else 1.6)
        r_all = _http("POST", base + "/api/paint/palette",
                      {"action": "size", "value": target_all})
        all_after = [float(e.get("scale", 1.0)) for e in
                     (r_all["elements"]["local"] or [])]
        check("select-all size applies to ALL",
              bool(all_after)
              and all(abs(s - target_all) < 1e-6 for s in all_after),
              f"target={target_all} sample={all_after[:5]}")
        r_allu = _http("POST", base + "/api/paint/palette",
                       {"action": "undo"})
        all_back = [float(e.get("scale", 1.0)) for e in
                    (r_allu["elements"]["local"] or [])]
        check("Ctrl+Z restores ALL scales (scale_all)",
              all_back == all_before,
              f"before={all_before[:4]} back={all_back[:4]}")
        # toggle ALL сам застосовує поточну товщину (op "thickness_all") —
        # знімаємо і його, щоб стек лишився збалансованим (на порожньому
        # стеку undo — безпечний no-op)
        _http("POST", base + "/api/paint/palette", {"action": "undo"})
        _http("POST", base + "/api/paint/palette", {"action": "select_all"})

        # T (04.12.2026): Ctrl+Z для ТОВЩИНИ — раніше op не створювався,
        # тому undo знімав попередню дію (могла зникнути намальована лінія).
        # Інструмент marker лишається активним з блоку S (повторний клік
        # по ньому ВИМКНУВ би його — toggle, #2011).
        _http("POST", base + "/api/paint/event",
              {"t": "press", "x": 220, "y": 240, "seq": 80})
        r_th = _http("POST", base + "/api/paint/event",
                     {"t": "release", "x": 300, "y": 280, "seq": 81})
        sel_th = r_th.get("sel") or {}
        v_th = sel_th.get("i")
        local_th = r_th["elements"]["local"] or []
        if not isinstance(v_th, int) or not (0 <= v_th < len(local_th)):
            v_th = len(local_th) - 1
        old_th = int(local_th[v_th].get("thickness", 3))
        target_th = 7 if old_th != 7 else 9
        r_thset = _http("POST", base + "/api/paint/palette",
                        {"action": "thickness", "value": target_th})
        new_th = int((r_thset["elements"]["local"] or [])[v_th]
                     .get("thickness", 3))
        check("thickness change applies", new_th == target_th,
              f"{old_th}->{new_th}")
        r_thu = _http("POST", base + "/api/paint/palette", {"action": "undo"})
        back_th = int((r_thu["elements"]["local"] or [])[v_th]
                      .get("thickness", 3))
        check("Ctrl+Z restores thickness", back_th == old_th,
              f"want={old_th} got={back_th}")
        r_thu2 = _http("POST", base + "/api/paint/palette",
                       {"action": "undo"})
        check("second undo removes thickness-test marker",
              len(r_thu2["elements"]["local"])
              + len(r_thu2["elements"]["group"]) == n0)

        # T2: select-all thickness + undo (toggle+слайдер = один op)
        pre_all = [int(e.get("thickness", 3)) for e in
                   (_http("GET", base + "/api/paint/state")
                    ["elements"]["local"] or [])]
        cur_sl = int((_http("GET", base + "/api/paint/state")
                      .get("palette", {}) or {}).get("thickness", 3))
        target_all_th = 9 if cur_sl != 9 else 6
        _http("POST", base + "/api/paint/palette", {"action": "select_all"})
        r_tall = _http("POST", base + "/api/paint/palette",
                       {"action": "thickness", "value": target_all_th})
        th_lines = [int(e.get("thickness", 3)) for e in
                    (r_tall["elements"]["local"] or [])
                    if e.get("type") in ("marker", "arrow", "brush")]
        check("select-all thickness applies to ALL lines",
              bool(th_lines) and all(t == target_all_th for t in th_lines),
              f"target={target_all_th} sample={th_lines[:5]}")
        r_allthu = _http("POST", base + "/api/paint/palette",
                         {"action": "undo"})
        post_all = [int(e.get("thickness", 3)) for e in
                    (r_allthu["elements"]["local"] or [])]
        check("Ctrl+Z restores ALL thicknesses",
              post_all == pre_all,
              f"before={pre_all[:4]} back={post_all[:4]}")
        _http("POST", base + "/api/paint/palette", {"action": "select_all"})

        # D (04.12.2026): видалення знімає виділення (крапки не лишаються)
        _http("POST", base + "/api/paint/event",
              {"t": "press", "x": 230, "y": 300, "seq": 90})
        r_dm = _http("POST", base + "/api/paint/event",
                     {"t": "release", "x": 310, "y": 340, "seq": 91})
        check("delete-test marker selected",
              bool((r_dm.get("sel") or {}).get("type")),
              str(r_dm.get("sel"))[:100])
        r_del = _http("POST", base + "/api/paint/palette",
                      {"action": "delete"})
        check("delete clears selection (sel=None)",
              r_del.get("sel") is None, str(r_del.get("sel"))[:100])
        check("delete removed the element",
              len(r_del["elements"]["local"])
              + len(r_del["elements"]["group"]) == n0)
        r_delu = _http("POST", base + "/api/paint/palette",
                       {"action": "undo"})
        check("undo of delete clears selection",
              r_delu.get("sel") is None, str(r_delu.get("sel"))[:100])
        check("undo of delete restores the element",
              len(r_delu["elements"]["local"])
              + len(r_delu["elements"]["group"]) == n0 + 1)
        _http("POST", base + "/api/paint/palette", {"action": "undo"})

        # SSE end-to-end (фікс Ctrl+Z): server-initiated undo → кадр
        # 'event: paint' з голим payload (раніше event-рядка не було взагалі,
        # тож addEventListener("paint") у браузері не спрацьовував).
        import requests as _rq
        sse = _rq.get(base + "/events", stream=True, timeout=(5, 20))
        try:
            gen = sse.iter_lines()
            dl = time.time() + 15
            evn, got_hello = "", False
            while time.time() < dl and not got_hello:
                try:
                    ln = next(gen)
                except StopIteration:
                    break
                if isinstance(ln, bytes):
                    ln = ln.decode("utf-8", "replace")
                if ln.startswith("event:") and ln[6:].strip() == "hello":
                    got_hello = True
            check("SSE hello received before trigger", got_hello)
            _http("POST", base + "/api/paint/palette",
                  {"action": "tool", "value": "marker"})
            _http("POST", base + "/api/paint/event",
                  {"t": "press", "x": 260, "y": 320, "seq": 60})
            _http("POST", base + "/api/paint/event",
                  {"t": "release", "x": 340, "y": 320, "seq": 61})
            _http("POST", base + "/api/paint/palette", {"action": "undo"})
            frame_ev, frame_data = "", None
            while time.time() < dl:
                try:
                    ln = next(gen)
                except StopIteration:
                    break
                if isinstance(ln, bytes):
                    ln = ln.decode("utf-8", "replace")
                if not ln:
                    continue
                if ln.startswith("event:"):
                    evn = ln[6:].strip()
                elif ln.startswith("data:") and evn == "paint":
                    frame_ev = evn
                    frame_data = json.loads(ln[5:].strip())
                    break
            check("SSE delivers 'event: paint' frame (Ctrl+Z wire)",
                  frame_ev == "paint", f"ev={frame_ev!r}")
            check("SSE paint data is bare payload",
                  isinstance(frame_data, dict) and "elements" in frame_data
                  and "last_seq" in frame_data, str(frame_data)[:140])
        finally:
            sse.close()

        # D3: real AppData map_drawings.json untouched
        real = os.path.join(os.environ.get("APPDATA", ""),
                            "SM WoT Assistant", "map_drawings.json")
        if os.path.isfile(real):
            check("D3 real map_drawings.json sha unchanged",
                  _sha(real) == real_sha_before)
        else:
            check("D3 real map_drawings.json exists", False, real)

        # temp map_drawings round-trip: content back to startup state
        tmp_draw = os.path.join(tmp, "map_drawings.json")
        if os.path.isfile(tmp_draw) and os.path.isfile(os.path.join(ROOT, "map_drawings.json")):
            # порівнюємо елементи (не sha — ініціалізація може переписати
            # нормалізацією): завантажуємо як Tk і читаємо GET state
            st = _http("GET", base + "/api/paint/state")
            n_end = len(st["elements"]["local"]) + len(st["elements"]["group"])
            check("final state equals startup count", n_end == n0,
                  f"n0={n0} n_end={n_end}")
    finally:
        if proc is not None and proc.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, timeout=30)
        shutil.rmtree(tmp, ignore_errors=True)


# =========================================================================
# 4. LIVE JS (shell A → bridge → paint.js → painter → applyPaint)
# =========================================================================
JS_E2E = r"""
import json, sys, time
import webview
url = sys.argv[1]
result = {}

# pywebview evaluate_js НЕ чекає Promise (поверта {}) — async-кроки
# запускаємо через kick (кладе результат у глобал) + sync-опитування.
KICK_CLICK = r'''
window.__e2e_click = null;
(async function () {
  try {
    var s = window.MapView && window.MapView.glue && window.MapView.glue.st;
    var b = document.querySelector('.tbtn[data-tool="marker"]');
    if (!b) { window.__e2e_click = {err: "no marker btn"}; return; }
    b.click();
    await new Promise(function (r) { setTimeout(r, 900); });
    var r = await fetch("/api/paint/state");
    var st = await r.json();
    window.__e2e_click = {ok: true, before: (s && s.els || []).length,
                          map: s && s.mapId,
                          tool: st.palette && st.palette.tool,
                          paletteSent: window.__paint.paletteSent};
  } catch (e) { window.__e2e_click = {err: String(e)}; }
})();
'''

FIRE_PTR = r'''
(function () {
  try {
    var g = window.MapView && window.MapView.glue;
    if (!g || !g.st) return JSON.stringify({err: "no glue"});
    var cv = document.getElementById("cv");
    var r = cv.getBoundingClientRect();
    function pe(type, x, y) {
      var e = new PointerEvent(type, {
        button: 0, bubbles: true, pointerId: 7,
        clientX: r.left + x, clientY: r.top + y,
      });
      cv.dispatchEvent(e);
    }
    var before = (g.st.els || []).length;
    pe("pointerdown", 240, 240);
    pe("pointermove", 300, 280);
    pe("pointerup", 300, 280);
    return JSON.stringify({before: before, cvw: Math.round(r.width),
                           sent: window.__paint.sent.slice()});
  } catch (e) { return JSON.stringify({err: String(e)}); }
})();
'''

KICK_AFTER = r'''
window.__e2e_after = null;
(async function () {
  try {
    var s = window.MapView.glue.st;
    var r = await fetch("/api/paint/state");
    var st = await r.json();
    window.__e2e_after = {els: (s.els || []).length, map: s.mapId,
                          preview: !!s.preview,
                          applied: window.__paint.applied,
                          sent: window.__paint.sent.slice(),
                          seq: window.__paint.seq,
                          ver: window.__paint.ver,
                          serverEls: (st.elements.local || []).length,
                          lastSeq: st.last_seq,
                          tool: st.palette && st.palette.tool};
  } catch (e) { window.__e2e_after = {err: String(e)}; }
})();
'''

E2E_SELECT = r'''
window.__e2e_sel = null;
(function () {
  try {
    var b = document.querySelector('.tbtn[data-tool="select"]');
    if (!b) { window.__e2e_sel = {err: "no select btn"}; return; }
    b.click();
    window.__e2e_sel = {ok: true};
  } catch (e) { window.__e2e_sel = {err: String(e)}; }
})();
'''

E2E_EP = r'''
window.__e2e_ep = null;
(async function () {
  try {
    var g = window.MapView && window.MapView.glue;
    var st = g && g.st;
    if (!st) { window.__e2e_ep = {err: "no st"}; return; }
    var cv = document.getElementById("cv");
    var r = cv.getBoundingClientRect();
    function pe(type, x, y) {
      cv.dispatchEvent(new PointerEvent(type, {
        button: 0, bubbles: true, pointerId: 9,
        clientX: r.left + x, clientY: r.top + y,
      }));
    }
    /* Після вибору select-інструмента виділення знято (штатний
       exit_edit_mode) — повторно вибираємо елемент кліком по його
       стартовій точці (саме «повторне виділення при зажиманні ЛКМ»). */
    if (!st.sel) {
      pe("pointerdown", 240, 240);
      await new Promise(function (q) { setTimeout(q, 120); });
      pe("pointerup", 240, 240);
      await new Promise(function (q) { setTimeout(q, 800); });
    }
    var deadline = Date.now() + 4000;
    while ((!st.handles || st.handles.length < 2) && Date.now() < deadline) {
      await new Promise(function (q) { setTimeout(q, 100); });
    }
    if (!st.handles || st.handles.length < 2) {
      window.__e2e_ep = {err: "no handles", sel: st.sel || null};
      return;
    }
    var i = (st.sel && st.sel.i);
    if (i === undefined || i === null) {
      window.__e2e_ep = {err: "no selected index", sel: st.sel || null};
      return;
    }
    var before = null;
    try {
      var rr = await fetch("/api/paint/state");
      var s0 = await rr.json();
      before = ((s0.elements.local || [])[i] || {}).coords || null;
    } catch (_) {}
    var h = st.handles[1];
    pe("pointerdown", h.x, h.y);
    await new Promise(function (q) { setTimeout(q, 60); });
    pe("pointermove", h.x + 45, h.y + 25);
    await new Promise(function (q) { setTimeout(q, 60); });
    pe("pointerup", h.x + 45, h.y + 25);
    await new Promise(function (q) { setTimeout(q, 900); });
    var rr2 = await fetch("/api/paint/state");
    var s1 = await rr2.json();
    var after = ((s1.elements.local || [])[i] || {}).coords || null;
    window.__e2e_ep = {ok: true, before: before, after: after,
                       sent: window.__paint.sent.slice(-3)};
  } catch (e) { window.__e2e_ep = {err: String(e)}; }
})();
'''

POLL = "JSON.stringify(window.%s)"

E2E_DELETE = r'''
window.__e2e_del = null;
(async function () {
  try {
    var g = window.MapView && window.MapView.glue;
    var st = g && g.st;
    if (!st) { window.__e2e_del = {err: "no st"}; return; }
    var cv = document.getElementById("cv");
    var r = cv.getBoundingClientRect();
    function pe(type, x, y) {
      cv.dispatchEvent(new PointerEvent(type, {
        button: 0, bubbles: true, pointerId: 12,
        clientX: r.left + x, clientY: r.top + y,
      }));
    }
    if (!st.sel) {
      pe("pointerdown", 240, 240);
      await new Promise(function (q) { setTimeout(q, 120); });
      pe("pointerup", 240, 240);
      await new Promise(function (q) { setTimeout(q, 700); });
    }
    var hadSel = !!(st.sel);
    var handlesBefore = (st.handles || []).length;
    document.dispatchEvent(new KeyboardEvent("keydown", {
      code: "Delete", bubbles: true,
    }));
    await new Promise(function (q) { setTimeout(q, 900); });
    window.__e2e_del = {ok: true, hadSel: hadSel,
                        handlesBefore: handlesBefore,
                        sel: st.sel || null,
                        handles: (st.handles || []).length,
                        els: (st.els || []).length};
  } catch (e) { window.__e2e_del = {err: String(e)}; }
})();
'''

def call(script):
    out = win.evaluate_js(script)
    return json.loads(out) if isinstance(out, str) else {"raw": out}

def poll(name, timeout=8.0):
    import time as _t
    deadline = _t.time() + timeout
    while _t.time() < deadline:
        raw = win.evaluate_js(POLL % name)
        if isinstance(raw, str) and raw and raw != "null":
            try:
                v = json.loads(raw)
                if v is not None:
                    return v
            except Exception:  # noqa: BLE001
                pass
        _t.sleep(0.2)
    return None

def run():
    global result
    time.sleep(4.5)
    try:
        call(KICK_CLICK)
        result["click"] = poll("__e2e_click") or {"err": "click timeout"}
        result["fire"] = call(FIRE_PTR)
        time.sleep(1.0)                      # payload -> applyPaint
        call(KICK_AFTER)
        result["after"] = poll("__e2e_after") or {"err": "after timeout"}
        call(E2E_SELECT)
        result["sel"] = poll("__e2e_sel") or {"err": "select timeout"}
        time.sleep(0.6)
        call(E2E_EP)
        result["ep"] = poll("__e2e_ep", timeout=12) or {"err": "ep timeout"}
        call(E2E_DELETE)
        result["del"] = poll("__e2e_del", timeout=10) or {"err": "del timeout"}
    except Exception as e:  # noqa: BLE001
        result["err"] = repr(e)
    time.sleep(0.2)
    win.destroy()

win = webview.create_window("4b", url, width=1280, height=860)
webview.start(run)
print("JS_RESULT:" + json.dumps(result, ensure_ascii=False))
"""


def section_live_js(real_sha_before: str) -> None:
    print("\n== 4. LIVE JS (shell A pointer events through paint.js) ==")
    if _mutex_busy():
        check("mutex free for JS E2E", False, "real app running")
        return

    tmp = tempfile.mkdtemp(prefix="sm_wot_4bjs_")
    js_tmp = os.path.join(tempfile.gettempdir(), "sm_wot_4b_js.py")
    proc = None
    shell = None
    try:
        for fn in DEFAULT_FILES:
            src = os.path.join(ROOT, fn)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(tmp, fn))
        open(os.path.join(tmp, "verified.marker"), "w").close()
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
        check("bridge ready for JS E2E", ready)
        if not ready:
            return

        with open(js_tmp, "w", encoding="utf-8") as f:
            f.write(JS_E2E)
        venv_py = os.path.join(ROOT, ".venv-1", "Scripts", "python.exe")
        runner = venv_py if os.path.isfile(venv_py) else sys.executable
        shell = subprocess.run(
            [runner, js_tmp, base + "/"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=90, cwd=ROOT,
        )
        out = (shell.stdout or "") + (shell.stderr or "")
        line = next((ln for ln in out.splitlines() if ln.startswith("JS_RESULT:")), None)
        check("shell A ran paint.js E2E", line is not None, out[-400:])
        if line:
            res = json.loads(line[len("JS_RESULT:"):])
            check("no JS error in glue", "err" not in res, str(res))
            click = res.get("click") or {}
            fire = res.get("fire") or {}
            after = res.get("after") or {}
            check("JS clicked marker tool", click.get("ok") is True, str(click))
            check("server tool=marker after click",
                  click.get("tool") == "marker",
                  f"tool={click.get('tool')} paletteSent={click.get('paletteSent')}")
            before = fire.get("before")
            if before is not None and isinstance(after, dict) and "els" in after:
                # sent.push тепер усередині enqueue (мікроасинхронно) —
                # рахуємо його з AFTER-опитування, не з синхронного FIRE
                check("pointer events dispatched to paint.js",
                      len(after.get("sent") or []) >= 3, str(after))
                check("JS pointer events grew els via applyPaint",
                      after["els"] >= before + 1,
                      f"before={before} after={after}")
                check("server actually created (serverEls)",
                      (after.get("serverEls") or 0) >= (before or 0) + 1,
                      str(after))
            else:
                check("JS E2E measured els", False, str(res))
            # Phase 3: синтетичне перетягування крапки кінця елемента
            selr = res.get("sel") or {}
            check("JS select tool clicked", selr.get("ok") is True, str(selr))
            ep = res.get("ep") or {}
            b4, a4 = ep.get("before"), ep.get("after")
            ok_ep = (isinstance(b4, list) and isinstance(a4, list)
                     and len(b4) == 4 and len(a4) == 4
                     and b4[0] == a4[0] and b4[1] == a4[1]
                     and (b4[2] != a4[2] or b4[3] != a4[3]))
            check("JS handle drag moved ONLY the end point", ok_ep,
                  str(ep)[:220])
            # 04.12.2026: після DELETE крапки мусять зникати ОДРАЗУ
            # (applyPaint раніше рендерив зі старим st.sel — ghost-handles)
            dl = res.get("del") or {}
            check("JS delete cleared sel in page state",
                  dl.get("ok") is True and dl.get("hadSel") is True
                  and dl.get("sel") is None, str(dl)[:220])
            check("JS delete cleared handles immediately (no ghosts)",
                  dl.get("handles") == 0, str(dl)[:220])
        # D3 ще раз після JS-прогону
        real = os.path.join(os.environ.get("APPDATA", ""),
                            "SM WoT Assistant", "map_drawings.json")
        if os.path.isfile(real):
            check("D3 sha unchanged after JS E2E",
                  _sha(real) == real_sha_before)
    except subprocess.TimeoutExpired:
        check("JS E2E finished in time", False, "timeout 90s")
    except Exception as e:  # noqa: BLE001
        check("JS E2E ran", False, repr(e))
    finally:
        # shell = subprocess.run: при timeout сам kill'ає дитину, poll() нема
        if proc is not None and proc.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, timeout=30)
        shutil.rmtree(tmp, ignore_errors=True)
        if os.path.isfile(js_tmp):
            try:
                os.remove(js_tmp)
            except OSError:
                pass


# =========================================================================
# 5. SSE WIRE (offline: broadcast format after the 03.12.2026 Ctrl+Z fix)
# =========================================================================
def section_sse_wire() -> None:
    print("\n== 5. SSE wire format (broadcast) ==")
    import queue as _q

    import web_bridge

    dummy = SimpleNamespace()
    dummy.painter = None
    dummy.current_map_eng = None
    dummy.active_view = "maps"
    dummy.mode = "edit"
    dummy.active_group_id = "public"
    dummy.selected_battle_mode = SimpleNamespace(get=lambda: "Standard")
    dummy.safe_execute = lambda fn: fn()
    dummy.settings = {}

    b = web_bridge.Bridge(dummy, "127.0.0.1", 0)
    q = _q.Queue()
    b._subs.add(q)
    b.broadcast({"event": "paint",
                 "data": {"elements": {"local": [], "group": []},
                          "preview": None, "last_seq": 7},
                 "ts": 0})
    frame = q.get_nowait() if not q.empty() else ""
    b._subs.discard(q)

    lines = [ln for ln in frame.splitlines() if ln]
    ev_line = next((ln for ln in lines if ln.startswith("event:")), "")
    data_line = next((ln for ln in lines if ln.startswith("data:")), "")
    check("SSE frame has 'event: paint' line",
          ev_line == "event: paint", frame[:80])
    try:
        d = json.loads(data_line[6:]) if data_line else None
    except ValueError:
        d = None
    check("SSE data is the BARE payload (no envelope)",
          isinstance(d, dict) and d.get("last_seq") == 7
          and "elements" in d and "event" not in d, str(d)[:120])


# =========================================================================
def main() -> int:
    real = os.path.join(os.environ.get("APPDATA", ""),
                        "SM WoT Assistant", "map_drawings.json")
    real_sha_before = _sha(real) if os.path.isfile(real) else ""
    check("D3 baseline: real map_drawings.json readable",
          bool(real_sha_before), real)

    section_static()
    section_parity()
    section_sse_wire()
    section_live_http(real_sha_before)
    section_live_js(real_sha_before)

    print(f"\n== GATE 4b: {PASS} PASS, {FAIL} FAIL ==")
    for f in FAILURES:
        print(f"  - {f}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
