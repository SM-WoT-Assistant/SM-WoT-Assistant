"""Headless page verification — Stage 1 of the Web UI migration.

Loads the spike page in headless Chrome, checks that the Stage-3 structure
(topbar, right palette, canvas, test panel) is really there, collects console
errors, and runs the in-page D2 FPS comparison (LOCAL vs ROUND-TRIP).

Run:  .venv-1\\Scripts\\python.exe web_ui\\spike\\page_test.py
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from spike_server import start_background, DEFAULT_PORT, is_up  # noqa: E402

try:  # the Windows console defaults to cp1251 and dies on box/gear glyphs
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

PORT = int(os.environ.get("SPIKE_PORT", str(DEFAULT_PORT)))
URL = f"http://127.0.0.1:{PORT}/"

EXPECT_TOPBAR = ["SETUP", "MAPS", "NEW", "SAVE", "LOAD", "COMMUNITY"]
EXPECT_TOOLS = 8     # select, move, marker, arrow, brush, text, POI, tree


def main() -> int:
    own_server = not is_up(PORT)
    httpd = start_background(PORT) if own_server else None
    time.sleep(0.2)

    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1300,900")
    opts.add_argument("--log-level=3")
    opts.add_experimental_option("excludeSwitches", ["enable-logging"])
    from selenium.webdriver.chrome.service import Service
    drv = webdriver.Chrome(options=opts, service=Service(
        creation_flags=getattr(__import__("subprocess"), "CREATE_NO_WINDOW", 0)))
    ok = True
    try:
        console: list[str] = []
        drv.execute_cdp_cmd("Runtime.enable", {})
        drv.get(URL)
        time.sleep(1.2)

        def probe(js: str):
            return drv.execute_script(js)

        print("[page] url:", drv.current_url, "| title:", drv.title)
        body = probe("return document.body.innerText")
        print("[page] body chars:", len(body or ""))

        # --- structure ---
        structure = probe("""
          return {
            topbar: [...document.querySelectorAll('#topbar .tb')].map(e=>e.textContent.trim()),
            views: [...document.querySelectorAll('#topbar .tb[data-view]')].map(e=>e.textContent.trim()),
            details: document.querySelectorAll('#palette details').length,
            summary: [...document.querySelectorAll('#palette summary')].map(e=>e.textContent.trim()),
            tools: document.querySelectorAll('#palette .mini.gl, #palette .mini.fa').length,
            swatches: document.querySelectorAll('#swatches .sw').length,
            canvas: !!document.getElementById('cv'),
            canvasW: document.getElementById('cv').width,
            canvasH: document.getElementById('cv').height,
            paletteW: document.getElementById('palette').getBoundingClientRect().width,
            topbarH: document.getElementById('topbar').getBoundingClientRect().height,
            bottom: document.getElementById('bottom').textContent.trim()
          };""")
        print("[page] structure:", json.dumps(structure, ensure_ascii=False, indent=2))

        for label in EXPECT_TOPBAR:
            hit = any(label in t for t in structure["topbar"])
            if not hit:
                print(f"  FAIL: topbar missing '{label}'")
                ok = False
        if structure["views"] != ["SETUP", "MAPS"]:
            print(f"  FAIL: views = {structure['views']}")
            ok = False
        if structure["tools"] < EXPECT_TOOLS:
            print(f"  FAIL: tools = {structure['tools']} (expected >= {EXPECT_TOOLS})")
            ok = False
        if structure["details"] < 6:
            print(f"  FAIL: palette sections = {structure['details']} (expected >= 6)")
            ok = False
        if not structure["canvas"] or structure["canvasW"] < 100:
            print(f"  FAIL: canvas {structure['canvas']} {structure['canvasW']}x{structure['canvasH']}")
            ok = False
        if structure["paletteW"] < 150:
            print(f"  FAIL: right palette width {structure['paletteW']}")
            ok = False

        # --- click interactivity (topbar button drives the status bar) ---
        probe("document.querySelector('#topbar .tb[data-view=ai_stats]').click()")
        time.sleep(0.15)
        st = probe("return document.getElementById('status').textContent")
        if "ai_stats" not in st and "SETUP" not in st:
            print(f"  FAIL: click did not update status bar: {st!r}")
            ok = False
        else:
            print(f"  OK: click -> status {st!r}")
        probe("document.querySelector('#topbar .tb[data-view=maps]').click()")

        # --- console errors ---
        errors = probe("""
          return (window.__errors || []);
        """)
        print("[page] recorded errors:", errors)

        # --- D2 FPS comparison inside the real browser ---
        print("[page] running LOCAL vs ROUND-TRIP (3 s each)…")
        res = probe("""
          const r = document.getElementById('runBoth');
          r.click();
          return true;""")
        deadline = time.time() + 30
        results = None
        while time.time() < deadline:
            time.sleep(0.5)
            results = probe("return window.__SPIKE_RESULTS || null")
            if results:
                break
        if not results:
            print("  FAIL: FPS test produced no results")
            ok = False
        else:
            a, b, verdict = results["a"], results["b"], results["verdict"]
            c = results.get("c")
            print(f"  LOCAL       fps={a['fps']:>6}  avg={a['avg']:>7} ms  p95={a['p95']:>7} ms  err={a['errors']}")
            print(f"  ROUND-TRIP  fps={b['fps']:>6}  avg={b['avg']:>7} ms  p95={b['p95']:>7} ms  "
                  f"err={b['errors']}  setup={b.get('setup_ms', '-')} ms")
            if c:
                print(f"  NAIVE       fps={c['fps']:>6}  avg={c['avg']:>7} ms  p95={c['p95']:>7} ms  err={c['errors']}")
            print(f"  VERDICT: {verdict}")
            if b["errors"] > 0:
                print("  FAIL: round-trip errors > 0")
                ok = False
            if b["fps"] < 45:
                print(f"  FAIL: round-trip fps {b['fps']} < 45")
                ok = False
            if b["p95"] > 16.7:
                print(f"  FAIL: round-trip p95 {b['p95']} > 16.7 ms")
                ok = False

        print("\n[page] " + ("PASS" if ok else "FAIL"))
        return 0 if ok else 1
    finally:
        try:
            drv.quit()
        except Exception:  # noqa: BLE001
            pass
        if httpd:
            httpd.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
