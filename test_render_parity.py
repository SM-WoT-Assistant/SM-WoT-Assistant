"""Gate 4a — display-list render parity: Python (reference) vs web JS (port).

D2 of docs/web-ui-migration.md: Python stays the source of truth; the JS
renderer must produce an IDENTICAL display-list for the same elements.

Reference side: painter._render_elements (painter.py:1582) driven with a
RecordingCanvas that captures every create_line/oval/rectangle/text call as
a prim. bbox() returns None, so the POI glyph-width path takes the
deterministic `sz * 0.8` fallback — the JS side uses the same fallback in
the golden path (no measure callback). Browser measureText fidelity is the
manual visual gate, not this test.

Scope:
 1. ELEMENT display-list (2803 real elements from AppData
    map_drawings.json, read-only) at 3 canvas geometries.
 2. MAP LAYER (grid + arena bases): MapRenderer.draw_grid/draw_arena_bases
    (same RecordingCanvas) vs MapView.gridPrims/basesPrims with
    MapView.imageRect — 2 maps x 2 modes x 3 geometries. This also validates
    the imageRect letterbox and the MODE_TO_INTERNAL table implicitly.
 3. Units: painter._dash_runs vs MapView.dashRuns (4 vectors) and
    painter._arrow_shape vs MapView.arrowShape (lw 1..12, "%.1f" round-trip).

Run:  .venv-1\\Scripts\\python.exe test_render_parity.py
Exit: 0 = ALL PASS, 1 = FAIL.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tkinter as tk
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

try:  # Windows console defaults to cp1251 and dies on glyph output
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

import config  # noqa: E402
import map_renderer as mr  # noqa: E402
from painter import MapPainter  # noqa: E402

DRAW_FILE = os.path.join(config.USER_DATA_DIR, "map_drawings.json")
MAP_DATA_FILE = os.path.join(config.BASE_DIR, "extracted_maps", "map_data.json")
MAPVIEW_JS = os.path.join(ROOT, "web_ui", "js", "mapview.js")
SIZES = [(800, 800), (1160, 800), (640, 900)]
MAP_LAYER_CASES = [
    ("105_germany", "Standard", "ctf"),
    ("105_germany", "Storm", "assault"),
    ("01_karelia", "Standard", "ctf"),
]
TOL = 1e-6
MAX_FAIL_PRINT = 15

PRIM_KEYS = {
    "line": ["p", "w", "c"],
    "seg": ["p", "w", "c", "ash", "ar"],
    "oval": ["cx", "cy", "r", "w", "c"],
    "ovalf": ["cx", "cy", "r", "c", "w"],
    "rectf": ["x1", "y1", "x2", "y2", "c"],
    "text": ["x", "y", "s", "f", "sz", "c", "b", "rot"],
}


class RecordingCanvas:
    """Fake tk.Canvas capturing create_* calls as display-list prims.

    bbox() -> None forces the deterministic sz*0.8 POI-width fallback on the
    reference side (mirrored by the JS golden path with measure=null).
    """

    def __init__(self) -> None:
        self.prims: list[dict] = []

    def delete(self, *args):  # noqa: ANN001 — painter deletes tags/ids
        pass

    def bbox(self, item):  # noqa: ANN001 — measurement only; None = fallback
        return None

    def create_line(self, *pts, fill=None, width=1, tags=None,
                    arrow=None, arrowshape=None, **kw):  # noqa: ANN001
        if arrow is not None:
            self.prims.append({
                "t": "seg", "p": [float(v) for v in pts], "w": width, "c": fill,
                "ash": [float(x) for x in str(arrowshape).split()],
                "ar": "end" if arrow == tk.LAST else "start",
            })
        else:
            self.prims.append({
                "t": "line", "p": [float(v) for v in pts], "w": width, "c": fill,
            })
        return "id"

    def create_oval(self, x1, y1, x2, y2, outline=None, width=1,
                    fill=None, tags=None, **kw):  # noqa: ANN001
        cx, cy, r = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2
        if fill is not None:
            self.prims.append({"t": "ovalf", "cx": cx, "cy": cy, "r": r,
                               "c": fill, "w": width})
        else:
            self.prims.append({"t": "oval", "cx": cx, "cy": cy, "r": r,
                               "c": outline, "w": width})
        return "id"

    def create_rectangle(self, x1, y1, x2, y2, fill=None, outline=None,
                         tags=None, **kw):  # noqa: ANN001
        self.prims.append({"t": "rectf", "x1": x1, "y1": y1,
                           "x2": x2, "y2": y2, "c": fill})
        return "id"

    def create_text(self, x, y, text=None, font=None, fill=None, tags=None,
                    state=None, angle=0, anchor=None, **kw):  # noqa: ANN001
        if state == "hidden":
            return "measure"
        fam, sz = font[0], font[1]
        bold = len(font) > 2 and font[2] == "bold"
        self.prims.append({"t": "text", "x": x, "y": y, "s": text, "f": fam,
                           "sz": sz, "c": fill, "b": bold, "rot": angle})
        return "id"


def load_all_elements() -> tuple[list[dict], int]:
    """Flatten every element from the live AppData drawings (read-only)."""
    with open(DRAW_FILE, encoding="utf-8") as f:
        drawings = json.load(f)
    els: list[dict] = []
    maps = 0
    for entry in drawings.values():
        if isinstance(entry, dict) and isinstance(entry.get("elements"), list):
            els.extend(entry["elements"])
            maps += 1
        elif isinstance(entry, list):
            els.extend(entry)
            maps += 1
    return els, maps


def py_display(elements: list[dict], cw: int, ch: int) -> list[dict]:
    painter = MapPainter.__new__(MapPainter)   # no Tk __init__ needed
    canvas = RecordingCanvas()
    painter._render_elements(canvas, elements, cw, ch)
    return canvas.prims


class _Var:
    """Stand-in for app.selected_battle_mode (tk.StringVar.get)."""

    def __init__(self, value: str) -> None:
        self._v = value

    def get(self) -> str:
        return self._v


def py_map_layer(map_id: str, ui_mode: str, cw: int, ch: int,
                 map_data: dict) -> tuple[list[dict], list[dict]]:
    """Run the REAL MapRenderer draw_grid + draw_arena_bases on a stub app."""
    canvas = RecordingCanvas()
    app = SimpleNamespace(
        battle_map_data_id=None,
        current_map_eng=map_id,
        map_data=map_data,
        selected_battle_mode=_Var(ui_mode),
        canvas=canvas,
    )
    r = mr.MapRenderer.__new__(mr.MapRenderer)
    r.app = app
    r.grid_border, r.grid_cols, r.grid_rows = 20, 10, 10
    r.draw_grid(cw, ch)
    grid = list(canvas.prims)
    canvas.prims.clear()
    r.draw_arena_bases(cw, ch)
    bases = list(canvas.prims)
    return grid, bases


def compare_prims(py: list[dict], js: list[dict], label: str) -> list[str]:
    fails: list[str] = []
    if len(py) != len(js):
        fails.append(f"{label}: count {len(py)} vs {len(js)}")
        return fails
    for i, (pa, pb) in enumerate(zip(py, js)):
        ta, tb = pa.get("t"), pb.get("t")
        if ta != tb:
            fails.append(f"{label}[{i}]: t {ta!r} vs {tb!r}")
            if len(fails) >= MAX_FAIL_PRINT:
                return fails
            continue
        for k in PRIM_KEYS.get(ta, []):
            va, vb = pa.get(k), pb.get(k)
            if isinstance(va, list) or isinstance(vb, list):
                if not isinstance(va, list) or not isinstance(vb, list) \
                        or len(va) != len(vb):
                    fails.append(f"{label}[{i}].{k}: shape {va!r} vs {vb!r}")
                    continue
                for j, (x, y) in enumerate(zip(va, vb)):
                    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                        if abs(x - y) > TOL:
                            fails.append(f"{label}[{i}].{k}[{j}]: {x} vs {y}")
                    elif x != y:
                        fails.append(f"{label}[{i}].{k}[{j}]: {x!r} vs {y!r}")
            elif isinstance(va, bool) or isinstance(vb, bool):
                if va != vb:
                    fails.append(f"{label}[{i}].{k}: {va!r} vs {vb!r}")
            elif isinstance(va, (int, float)) and isinstance(vb, (int, float)):
                if abs(va - vb) > TOL:
                    fails.append(f"{label}[{i}].{k}: {va} vs {vb}")
            elif va != vb:
                fails.append(f"{label}[{i}].{k}: {va!r} vs {vb!r}")
            if len(fails) >= MAX_FAIL_PRINT:
                return fails
    return fails


def main() -> int:
    ok = True
    els, maps = load_all_elements()
    hist: dict[str, int] = {}
    for e in els:
        hist[e.get("type", "?")] = hist.get(e.get("type", "?"), 0) + 1
    print(f"[data] {DRAW_FILE}")
    print(f"[data] maps={maps} elements={len(els)} types={hist}")
    if not els:
        print("FAIL: no elements loaded")
        return 1

    painter = MapPainter.__new__(MapPainter)

    # ---------- selenium (one driver for all checks) ----------
    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
    except ImportError as exc:
        print(f"FAIL: selenium unavailable in this interpreter: {exc}")
        return 1

    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--log-level=3")
    opts.add_experimental_option("excludeSwitches", ["enable-logging"])
    drv = webdriver.Chrome(options=opts, service=Service(
        creation_flags=getattr(subprocess, "CREATE_NO_WINDOW", 0)))
    try:
        drv.get("about:blank")
        with open(MAPVIEW_JS, encoding="utf-8") as f:
            src = f.read()
        # selenium wraps the script in a function — export explicitly
        drv.execute_script(src + "\nwindow.MapView = MapView;")

        # ---------- units: dash runs ----------
        dash_cases = [
            ([0, 0, 100, 0], 10.0, 6.0),
            ([0, 0, 50, 0, 50, 50], 7.8, 4.5),
            ([0, 0, 0, 0, 10, 0], 5.0, 3.0),
            ([10, 10, 13, 14], 2.6, 1.5),
        ]
        js_dash = drv.execute_script("""
            const out = [];
            for (const c of arguments[0])
              out.push(MapView.dashRuns(c[0], c[1], c[2]));
            return out;
        """, dash_cases)
        for idx, (pts, on, off) in enumerate(dash_cases):
            py_runs = painter._dash_runs(pts, on, off)
            js_runs = js_dash[idx]
            if len(py_runs) != len(js_runs):
                print(f"FAIL: dash[{idx}] runs {len(py_runs)} vs {len(js_runs)}")
                ok = False
                continue
            f2 = compare_prims(
                [{"t": "line", "p": r, "w": 1, "c": "#0"} for r in py_runs],
                [{"t": "line", "p": r, "w": 1, "c": "#0"} for r in js_runs],
                f"dash[{idx}]")
            if f2:
                print(f"FAIL: dash[{idx}]: {f2[:3]}")
                ok = False
        print(f"[unit] dashRuns x{len(dash_cases)}: "
              + ("PASS" if ok else "see FAILs above"))

        # ---------- units: arrow shape (string round-trip) ----------
        lws = list(range(1, 13))
        js_shapes = drv.execute_script(
            "return arguments[0].map(lw => MapView.arrowShape(lw));", lws)
        shape_ok = True
        for lw, js_s in zip(lws, js_shapes):
            py_s = painter._arrow_shape(lw)
            if py_s != js_s:
                print(f"FAIL: arrowShape({lw}): {py_s!r} vs {js_s!r}")
                shape_ok = False
                ok = False
        print(f"[unit] arrowShape lw1..12: {'PASS' if shape_ok else 'FAIL'}")

        # ---------- units: scale != thickness (04.12.2026) ----------
        # obj.scale масштабує «мальовані елементи» (коло marker, шрифти,
        # POI), але НЕ товщину ліній: lw = thickness*sc (без scale).
        scale_els = [
            {"type": "arrow", "coords": [0.1, 0.1, 0.9, 0.9],
             "color": "#ff0000", "thickness": 4, "scale": 1.3,
             "modes": ["Standard"], "classes": [], "text": "", "poi": [],
             "arrow_start": False, "arrow_end": False, "norm": "img"},
            {"type": "marker", "coords": [0.2, 0.2, 0.6, 0.6],
             "color": "#00ff00", "thickness": 4, "scale": 1.3,
             "modes": ["Standard"], "classes": [], "text": "", "poi": [],
             "norm": "img"},
        ]
        py_sz = py_display(scale_els, 800, 800)
        js_sz = drv.execute_script(
            "return MapView.buildDisplayList(arguments[0], 800, 800);",
            scale_els)
        f_sz = compare_prims(py_sz, js_sz, "scale13")
        line_w = [p.get("w") for p in py_sz
                  if p.get("t") in ("line", "seg")]
        oval_r = [p.get("r") for p in py_sz if p.get("t") == "oval"]
        # 800x800 → sc=1.0; lw = 4*1.0 = 4 (НЕ 4*1.3=5.2 → 5) для ВСІХ ліній
        lw_ok = bool(line_w) and all(w == 4 for w in line_w)
        # коло marker масштабується сайзом: r12 = int(12*1.3) = 15
        r_ok = bool(oval_r) and max(oval_r) == 15
        if f_sz:
            print(f"FAIL: scale13 parity: {f_sz[:3]}")
            ok = False
        if not lw_ok:
            print(f"FAIL: line widths depend on scale: {line_w[:8]}")
            ok = False
        if not r_ok:
            print(f"FAIL: marker radius not scaled by size: {oval_r}")
            ok = False
        print("[unit] scale!=thickness (lw=thickness, icons scaled): "
              + ("PASS" if f_sz == [] and lw_ok and r_ok else "FAIL"))

        # ---------- display-list parity at 3 sizes ----------
        for cw, ch in SIZES:
            py_prims = py_display(els, cw, ch)
            js_prims = drv.execute_script(
                "return MapView.buildDisplayList(arguments[0], arguments[1], arguments[2]);",
                els, cw, ch)
            fails = compare_prims(py_prims, js_prims, f"{cw}x{ch}")
            status = "PASS" if not fails else "FAIL"
            print(f"[parity] {cw}x{ch}: py={len(py_prims)} js={len(js_prims)} "
                  f"-> {status}")
            for msg in fails:
                print(f"    {msg}")
            if fails:
                ok = False

        # ---------- map layer: imageRect + grid + arena bases ----------
        print("[map-layer] imageRect + grid + bases parity:")
        with open(MAP_DATA_FILE, encoding="utf-8") as f:
            map_data = json.load(f)
        for map_id, ui_mode, internal in MAP_LAYER_CASES:
            entry = map_data.get(map_id)
            if not isinstance(entry, dict):
                print(f"FAIL: no map_data entry for {map_id}")
                ok = False
                continue
            for cw, ch in SIZES:
                py_g, py_b = py_map_layer(map_id, ui_mode, cw, ch, map_data)
                js = drv.execute_script("""
                    const data = arguments[0], im = arguments[1];
                    const cw = arguments[2], ch = arguments[3];
                    const R = MapView.imageRect(cw, ch);
                    if (!R) return {grid: [], bases: []};
                    return {grid: MapView.gridPrims(data, im, R, cw, ch),
                            bases: MapView.basesPrims(data, im, R, cw, ch)};
                """, entry, internal, cw, ch) or {}
                js_g = js.get("grid") or []
                js_b = js.get("bases") or []
                f_g = compare_prims(py_g, js_g,
                                    f"{map_id}/{ui_mode} {cw}x{ch} grid")
                f_b = compare_prims(py_b, js_b,
                                    f"{map_id}/{ui_mode} {cw}x{ch} bases")
                status = "PASS" if not f_g and not f_b else "FAIL"
                print(f"[map-layer] {map_id}/{ui_mode} {cw}x{ch}: "
                      f"grid {len(py_g)}/{len(js_g)} "
                      f"bases {len(py_b)}/{len(js_b)} -> {status}")
                for msg in (f_g + f_b)[:MAX_FAIL_PRINT]:
                    print(f"    {msg}")
                if f_g or f_b:
                    ok = False
    finally:
        try:
            drv.quit()
        except Exception:  # noqa: BLE001
            pass

    print("\nGATE 4a: " + ("ALL PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
