"""Spike server for Web UI migration — Stage 1 (docs/web-ui-migration.md).

Stdlib only (no Flask/WSGI dependency) so it runs under any project venv.
It is NOT the production bridge (Stage 2 will use Flask, proven by admin_web);
this server exists to answer one question:

  does a Python-owned painting pipeline (D2: Python = source of truth,
  JS = dumb terminal) have a low enough round-trip to drag at 60 FPS?

Endpoints
  GET  /                -> static/index.html (shell skeleton + FPS test)
  GET  /static/<file>   -> files from ./static
  GET  /api/health      -> {"ok": true, "pid": N}
  POST /api/move        -> {"x","y","w","h","elements","drag_idx","t"}
                           -> {"prims": [...], "server_us": N, "server_t": N}

The render below is a STRUCTURAL approximation of painter._render_elements
(painter.py:1582) — same dash rule (2.6*lw / 1.5*lw), same arrow shape
constants, same base sizes. Pixel identity with painter.py is NOT claimed
here; it is Gate 4 (golden tests) of the migration plan.
"""
from __future__ import annotations

import json
import math
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
DEFAULT_PORT = 8777

DASH_ON_K = 2.6    # painter.py:1515  on  = 2.6 * lw
DASH_OFF_K = 1.5   # painter.py:1516  off = 1.5 * lw
ARROW_FWD_K = 16.0  # painter._arrow_shape: k = lw/3 -> (16k, 20k, 6k)
ARROW_SIDE_K = 20.0
ARROW_SMOOTH_K = 6.0

SERVER_START = time.time()

# Session scene store for the delta protocol: the element list is uploaded once,
# per-move requests carry only (drag_idx, u, v) and the response carries only the
# moved element's primitives. This is what a real bridge must do — re-sending the
# whole scene every mouse-move is pure JSON overhead (measured Stage 1).
_SCENES: dict[str, dict] = {}
_SCENES_LOCK = threading.Lock()
_SCENE_SEQ = [0]


# --------------------------------------------------------------------------------------
# geometry helpers (mirror of the Tk implementation, in pixels)
# --------------------------------------------------------------------------------------
def arrow_shape(lw: float) -> tuple[float, float, float]:
    k = lw / 3.0
    return ARROW_FWD_K * k, ARROW_SIDE_K * k, ARROW_SMOOTH_K * k


def dash_runs(points, on: float, off: float):
    """Explicit dash segments — Tk's -dash is unreliable (#2009), so painter.py
    builds the runs itself. `on`/`off` are lengths in px; runs alternate
    on (kept) / off (discarded)."""
    if len(points) < 2:
        return [list(points)] if points else []
    runs, cur = [], []
    on_run, remaining = True, on
    for i in range(1, len(points)):
        x1, y1 = points[i - 1]
        x2, y2 = points[i]
        seg = math.hypot(x2 - x1, y2 - y1)
        if seg <= 0:
            continue
        ux, uy = (x2 - x1) / seg, (y2 - y1) / seg
        pos = 0.0
        while pos < seg - 1e-9:
            take = min(remaining, seg - pos)
            if on_run:
                if not cur:  # fresh run starts at the current walk position
                    cur.append((x1 + ux * pos, y1 + uy * pos))
                cur.append((x1 + ux * (pos + take), y1 + uy * (pos + take)))
            pos += take
            remaining -= take
            if remaining <= 1e-9:
                if on_run:
                    if len(cur) > 1:
                        runs.append(cur)
                    cur = []
                on_run = not on_run
                remaining = on if on_run else off
    if on_run and len(cur) > 1:
        runs.append(cur)
    return runs


def arrow_polygon(x1, y1, x2, y2, lw):
    fwd, side, _smooth = arrow_shape(lw)
    d = math.hypot(x2 - x1, y2 - y1)
    if d < 1e-6:
        return []
    ux, uy = (x2 - x1) / d, (y2 - y1) / d
    px, py = -uy, ux
    bx, by = x2 - ux * fwd, y2 - uy * fwd
    half = side / 2.0
    return [[x2, y2], [bx + px * half, by + py * half], [bx - px * half, by - py * half]]


# --------------------------------------------------------------------------------------
# display list  (one primitive array per scene render)
# --------------------------------------------------------------------------------------
def _render_element(i, el, w, h, drag_idx, u, v, sc):
    """Primitives for ONE element (shared by the full-scene and delta paths)."""
    typ = el.get("type", "arrow")
    color = el.get("color", "#ffaa00")
    lw = max(1.0, float(el.get("thickness", 3)) * sc * float(el.get("scale", 1.0)))
    coords = list(el.get("coords", []))
    if drag_idx is not None and i == drag_idx:
        coords = _move_element(typ, coords, u, v)
    prims = []
    if typ == "marker":
        if len(coords) >= 4:
            x1, y1, x2, y2 = coords[0] * w, coords[1] * h, coords[2] * w, coords[3] * h
            for run in dash_runs([(x1, y1), (x2, y2)], DASH_ON_K * lw, DASH_OFF_K * lw):
                prims.append({"k": "line", "pts": run, "color": color, "lw": lw})
            prims.append({"k": "poly", "pts": arrow_polygon(x1, y1, x2, y2, lw),
                          "color": color, "fill": color})
            prims.append({"k": "circle", "x": x1, "y": y1, "r": 12 * sc,
                          "color": color, "lw": lw})
            prims.append({"k": "circle", "x": x1, "y": y1, "r": 4 * sc,
                          "color": "#ffffff", "lw": 0, "fill": "#ffffff"})
    elif typ == "arrow":
        if len(coords) >= 4:
            x1, y1, x2, y2 = coords[0] * w, coords[1] * h, coords[2] * w, coords[3] * h
            for run in dash_runs([(x1, y1), (x2, y2)], DASH_ON_K * lw, DASH_OFF_K * lw):
                prims.append({"k": "line", "pts": run, "color": color, "lw": lw})
            prims.append({"k": "poly", "pts": arrow_polygon(x1, y1, x2, y2, lw),
                          "color": color, "fill": color})
    elif typ == "brush":
        pts = [(coords[j] * w, coords[j + 1] * h)
               for j in range(0, len(coords) - 1, 2)]
        if len(pts) >= 2:
            for run in dash_runs(pts, DASH_ON_K * lw, DASH_OFF_K * lw):
                prims.append({"k": "line", "pts": run, "color": color, "lw": lw})
            if el.get("arrow_end"):
                prims.append({"k": "poly",
                              "pts": arrow_polygon(*pts[-2], *pts[-1], lw),
                              "color": color, "fill": color})
            if el.get("arrow_start"):
                prims.append({"k": "poly",
                              "pts": arrow_polygon(*pts[1], *pts[0], lw),
                              "color": color, "fill": color})
    elif typ == "text":
        if len(coords) >= 2:
            prims.append({"k": "text", "x": coords[0] * w, "y": coords[1] * h,
                          "txt": el.get("text", "T"), "size": 10 * sc,
                          "color": color})
    return prims


def render_scene(elements, w: float, h: float, drag_idx: int | None, u: float, v: float):
    """Full display list for a scene in which element `drag_idx` moved to (u, v).
    Mirrors painter._render_elements ordering."""
    sc = min(w, h) / 800.0
    prims = []
    for i, el in enumerate(elements):
        prims.extend(_render_element(i, el, w, h, drag_idx, u, v, sc))
    return prims


def _move_element(typ, coords, u, v):
    """Same move semantics as painter.on_move_*: the whole object is translated by
    the delta of its anchor point (first pair)."""
    if len(coords) < 2:
        return coords
    if typ == "marker" and len(coords) >= 4:
        dx, dy = u - coords[0], v - coords[1]
        return [coords[0] + dx, coords[1] + dy, coords[2] + dx, coords[3] + dy]
    if typ == "arrow" and len(coords) >= 4:
        dx, dy = u - coords[0], v - coords[1]
        return [coords[0] + dx, coords[1] + dy, coords[2] + dx, coords[3] + dy]
    dx, dy = u - coords[0], v - coords[1]
    out = []
    for j in range(0, len(coords) - 1, 2):
        out.extend([coords[j] + dx, coords[j + 1] + dy])
    return out


# --------------------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "SpikeServer/1"

    def log_message(self, format, *args):  # noqa: A002 - parent's signature
        pass

    def _send(self, code: int, payload, ctype="application/json; charset=utf-8"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            return self._file("index.html", "text/html; charset=utf-8")
        if path.startswith("/static/"):
            return self._file(path[len("/static/"):], "text/html; charset=utf-8")
        if path == "/api/health":
            return self._send(200, {"ok": True, "pid": os.getpid(),
                                    "uptime_s": round(time.time() - SERVER_START, 1)})
        self._send(404, {"error": "not found"})

    def _file(self, rel, ctype):
        full = os.path.normpath(os.path.join(STATIC_DIR, rel))
        if not full.startswith(STATIC_DIR) or not os.path.isfile(full):
            return self._send(404, {"error": "no file"})
        with open(full, "rb") as fp:
            return self._send(200, fp.read(), ctype)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path not in ("/api/move", "/api/scene", "/api/move_delta", "/api/scene_static"):
            return self._send(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(n).decode("utf-8"))
            t0 = time.perf_counter()

            if path == "/api/scene":            # upload once per scene
                with _SCENES_LOCK:
                    _SCENE_SEQ[0] += 1
                    sid = f"s{_SCENE_SEQ[0]}"
                    _SCENES[sid] = {"elements": data.get("elements", []),
                                    "w": float(data.get("w", 900)),
                                    "h": float(data.get("h", 900))}
                compute_us = int((time.perf_counter() - t0) * 1_000_000)
                return self._send(200, {"scene_id": sid, "server_us": compute_us})

            if path == "/api/scene_static":     # full display list of a stored scene
                with _SCENES_LOCK:
                    scene = _SCENES.get(data.get("scene_id"))
                if not scene:
                    return self._send(410, {"error": "unknown scene_id"})
                prims = render_scene(scene["elements"], scene["w"], scene["h"],
                                     None, 0.5, 0.5)
                compute_us = int((time.perf_counter() - t0) * 1_000_000)
                return self._send(200, {"prims": prims, "server_us": compute_us})

            if path == "/api/move_delta":       # per-move: ONLY the dragged element
                sid = data.get("scene_id")
                with _SCENES_LOCK:
                    scene = _SCENES.get(sid)
                if not scene:
                    return self._send(410, {"error": "unknown scene_id"})
                idx = int(data.get("drag_idx", 0))
                els = scene["elements"]
                if not (0 <= idx < len(els)):
                    return self._send(422, {"error": "drag_idx out of range"})
                sc = min(scene["w"], scene["h"]) / 800.0
                prims = _render_element(idx, els[idx], scene["w"], scene["h"], idx,
                                        float(data.get("u", .5)), float(data.get("v", .5)), sc)
                compute_us = int((time.perf_counter() - t0) * 1_000_000)
                return self._send(200, {"prims": prims, "server_us": compute_us})

            # naive protocol: whole scene in, whole display list out
            prims = render_scene(
                data.get("elements", []),
                float(data.get("w", 900)), float(data.get("h", 900)),
                data.get("drag_idx"),
                float(data.get("u", 0.5)), float(data.get("v", 0.5)),
            )
            compute_us = int((time.perf_counter() - t0) * 1_000_000)
            self._send(200, {"prims": prims, "server_us": compute_us,
                             "server_t": data.get("t")})
        except Exception as exc:  # noqa: BLE001 - spike must never kill the server
            self._send(500, {"error": f"{type(exc).__name__}: {exc}"})


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # a browser that closes a keep-alive connection must not spam the console
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def serve(port: int = DEFAULT_PORT):
    httpd = _Server(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    return httpd


def start_background(port: int = DEFAULT_PORT):
    httpd = serve(port)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def is_up(port: int = DEFAULT_PORT) -> bool:
    import socket
    with socket.socket() as s:
        s.settimeout(0.3)
        try:
            return s.connect_ex(("127.0.0.1", port)) == 0
        except OSError:
            return False


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    print(f"[spike] serving {STATIC_DIR} on http://127.0.0.1:{port}/")
    serve(port).serve_forever()
