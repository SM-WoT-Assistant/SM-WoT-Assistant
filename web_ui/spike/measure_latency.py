"""Headless latency measurement for decision D2 (Stage 1 of the migration plan).

Question: if Python owns the painting pipeline (painter.py) and the browser is a
dumb terminal, is the round-trip fast enough for 60 FPS dragging?

Measures, for several element counts:
  compute  - render_scene() called in-process (Python render cost)
  total    - POST /api/move over loopback HTTP with a reused connection
  overhead - total - compute (HTTP + JSON parse)

Run:  .venv-1\\Scripts\\python.exe web_ui\\spike\\measure_latency.py
"""
from __future__ import annotations

import http.client
import json
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from spike_server import render_scene, start_background, DEFAULT_PORT  # noqa: E402

PORT = int(os.environ.get("SPIKE_PORT", str(DEFAULT_PORT)))


def make_elements(n: int, seed: int = 1337):
    """Same deterministic distribution as the JS test page."""
    state = seed & 0xFFFFFFFF
    out = []
    def rnd():
        nonlocal state
        state = (state + 0x6D2B79F5) & 0xFFFFFFFF
        t = state
        t = ((t ^ (t >> 15)) * (1 | t)) & 0xFFFFFFFF
        t = (t + (((t ^ (t >> 7)) * (61 | t)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        t = t ^ (t >> 14)
        return t / 4294967296

    for i in range(n):
        r = rnd()
        typ = "marker" if r < 0.15 else ("arrow" if r < 0.55 else ("text" if r < 0.75 else "brush"))
        x, y = rnd(), rnd()
        color = "#ffaa00"
        if typ in ("marker", "arrow"):
            out.append({"type": typ, "color": color, "thickness": 1 + rnd() * 4,
                        "scale": 0.6 + rnd(),
                        "coords": [x, y, x + (rnd() - .5) * .18, y + (rnd() - .5) * .18],
                        "text": ""})
        elif typ == "text":
            out.append({"type": "text", "color": color, "thickness": 2, "scale": 1,
                        "coords": [x, y], "text": "north"})
        else:
            c = [x, y]
            segs = 3 + (i % 5)
            for _ in range(segs):
                c.extend([c[-2] + (rnd() - .5) * .10, c[-1] + (rnd() - .5) * .10])
            out.append({"type": "brush", "color": color, "thickness": 2 + rnd() * 3,
                        "scale": 1, "coords": c, "arrow_end": i % 3 == 0})
    return out


def pct(vals, p):
    if not vals:
        return 0.0
    s = sorted(vals)
    return s[min(len(s) - 1, int(len(s) * p))]


def main():
    start_background(PORT)
    time.sleep(0.2)
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    print(f"[spike] server pid-local on 127.0.0.1:{PORT}")

    results = {}
    print(f"{'elements':>9} | {'naive full-scene total ms':>30} | {'delta total ms':>26} | verdict")
    print("-" * 104)
    for n in (50, 100, 300, 800, 1500):
        els = make_elements(n)
        compute, total = [], []

        # warm-up
        for i in range(5):
            render_scene(els, 900, 900, 0, 0.5, 0.5)

        for i in range(60):
            u = 0.5 + 0.3 * ((i % 40) / 40)
            v = 0.5 + 0.3 * (((i * 7) % 40) / 40)
            t0 = time.perf_counter()
            render_scene(els, 900, 900, 0, u, v)
            compute.append((time.perf_counter() - t0) * 1000)

        body = None
        payload = None
        for i in range(60):
            u = 0.5 + 0.3 * ((i % 40) / 40)
            v = 0.5 + 0.3 * (((i * 7) % 40) / 40)
            body = json.dumps({"w": 900, "h": 900, "elements": els,
                               "drag_idx": 0, "u": u, "v": v}).encode()
            t0 = time.perf_counter()
            conn.request("POST", "/api/move", body=body,
                         headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            payload = resp.read()
            total.append((time.perf_counter() - t0) * 1000)

        # ---- delta protocol: scene uploaded ONCE, then (idx,u,v) only ----
        up = json.dumps({"elements": els, "w": 900, "h": 900}).encode()
        conn.request("POST", "/api/scene", body=up,
                     headers={"Content-Type": "application/json"})
        sid = json.loads(conn.getresponse().read())["scene_id"]
        delta, delta_size = [], 0
        for i in range(60):
            u = 0.5 + 0.3 * ((i % 40) / 40)
            v = 0.5 + 0.3 * (((i * 7) % 40) / 40)
            b = json.dumps({"scene_id": sid, "drag_idx": 0, "u": u, "v": v}).encode()
            t0 = time.perf_counter()
            conn.request("POST", "/api/move_delta", body=b,
                         headers={"Content-Type": "application/json"})
            raw = conn.getresponse().read()
            delta.append((time.perf_counter() - t0) * 1000)
            delta_size = len(raw)

        c_med, t_med = statistics.median(compute), statistics.median(total)
        c_p95, t_p95 = pct(compute, .95), pct(total, .95)
        d_med, d_p95 = statistics.median(delta), pct(delta, .95)
        overhead = t_med - c_med
        ok = d_p95 <= 16.7
        results[n] = {"compute_p50": round(c_med, 3), "compute_p95": round(c_p95, 3),
                      "naive_p50": round(t_med, 3), "naive_p95": round(t_p95, 3),
                      "naive_overhead_p50": round(overhead, 3),
                      "delta_p50": round(d_med, 3), "delta_p95": round(d_p95, 3),
                      "delta_resp_bytes": delta_size,
                      "prims": len(json.loads(payload)["prims"]) if payload else 0,
                      "verdict": "OK(60fps)" if ok else "SLOW"}
        print(f"{n:>9} | p50={t_med:7.2f}  p95={t_p95:7.2f}  "
              f"(compute p50={c_med:5.2f}) | p50={d_med:5.2f}  p95={d_p95:5.2f} "
              f"({delta_size}B) | {'OK(60fps)' if ok else 'SLOW'}")

    print("-" * 104)
    print(f"primitives per render: " + ", ".join(f"{n}el->{results[n]['prims']}p"
                                                  for n in sorted(results)))
    worst_naive = max(r["naive_p95"] for r in results.values())
    worst_delta = max(r["delta_p95"] for r in results.values())
    print(f"\nNAIVE  worst p95 = {worst_naive:6.2f} ms  -> {'VIABLE' if worst_naive <= 16.67 else 'NOT VIABLE'}")
    print(f"DELTA  worst p95 = {worst_delta:6.2f} ms  -> {'VIABLE' if worst_delta <= 16.67 else 'NOT VIABLE'}  (60 FPS budget = 16.67 ms)")
    print("D2 VERDICT: " + ("VIABLE with delta protocol" if worst_delta <= 16.67
                            else "NOT VIABLE"))
    print(json.dumps(results, indent=2))
    conn.close()
    return 0 if worst_delta <= 16.67 else 1


if __name__ == "__main__":
    raise SystemExit(main())
