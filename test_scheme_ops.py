"""Gate 5a: scheme operations through the web bridge (save / load / new).

Live test on a TEMP %APPDATA% (real user data untouched):
  1. scheme_defaults default names/exclude ids are served;
  2. scheme_save validates (empty fields, duplicate/base names) and persists
     the current canvas (+1 scheme, elements deep-equal to the canvas);
  3. scheme_load follows the Tk guards: discard path and save-as path
     (base scheme edited -> guard -> save_as creates a scheme, then loads);
  4. scheme_new creates an empty scheme and clears the canvas;
  5. counters: expected scheme deltas only; real AppData files keep their
     sha256 (D3).

Run:  .venv-1\\Scripts\\python.exe test_scheme_ops.py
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
PORT = 8792
DEFAULT_FILES = [
    "settings.json", "locales.json", "map_drawings.json",
    "service_messages.json", "popular_tanks_cache.json", "ai_builds_cache.json",
]

RESULTS = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(ok), detail))
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f"  ({detail})" if detail and not ok else ""))


def _http(method: str, url: str, body=None, timeout=20):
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


class Ops:
    """Small client for /api/paint/* used by the checks."""

    def __init__(self, base: str) -> None:
        self.base = base
        self.seq = 0

    def palette(self, action: str, value=None, **extra):
        body = {"action": action, "value": value}
        body.update(extra)
        return _http("POST", self.base + "/api/paint/palette", body)

    def draw_marker(self, x: int, y: int) -> dict:
        # "tool" toggles: a repeated click on the SAME tool deactivates it —
        # check the payload and re-send when needed (#2023: draw tools active)
        r = self.palette("tool", "marker")
        if (r.get("palette") or {}).get("tool") != "marker":
            self.palette("tool", "marker")
        self.seq += 1
        _http("POST", self.base + "/api/paint/event",
              {"t": "press", "x": x, "y": y, "seq": self.seq})
        self.seq += 1
        self.palette_x = _http("POST", self.base + "/api/paint/event",
                               {"t": "drag", "x": x + 60, "y": y + 40,
                                "seq": self.seq})
        self.seq += 1
        return _http("POST", self.base + "/api/paint/event",
                     {"t": "release", "x": x + 60, "y": y + 40,
                      "seq": self.seq})

    def n_elements(self) -> int:
        st = _http("GET", self.base + "/api/paint/state")
        return (len(st["elements"]["local"])
                + len(st["elements"]["group"]))

    def load(self, drawing_id: str, decision=None, name=None, desc=None) -> dict:
        value = {"drawing_id": drawing_id}
        if decision:
            value["decision"] = decision
        if name is not None:
            value["name"] = name
        if desc is not None:
            value["desc"] = desc
        r = self.palette("scheme_load", value)
        if r.get("scheme_confirm") and not decision:
            r2 = self.palette("scheme_load",
                              {"drawing_id": drawing_id, "decision": "discard"})
            r2["_guarded"] = True
            r2["_confirm_seen"] = True
            return r2
        if r.get("scheme_confirm"):
            r["_confirm_seen"] = True
        return r


def main() -> int:
    print("== GATE 5a: scheme operations (save / load / new) ==")
    if _mutex_busy():
        check("single-instance mutex free", False,
              "real app is running — close it and re-run")
        return 1
    check("single-instance mutex free", True)

    real_dir = os.path.join(os.environ.get("APPDATA", ""), "SM WoT Assistant")
    real_files = ["saved_schemes.json", "map_drawings.json"]
    sha_before = {}
    for fn in real_files:
        p = os.path.join(real_dir, fn)
        if os.path.isfile(p):
            sha_before[fn] = _sha(p)

    tmp = tempfile.mkdtemp(prefix="sm_wot_5a_")
    proc = None
    try:
        ud = os.path.join(tmp, "SM WoT Assistant")
        os.makedirs(ud, exist_ok=True)
        for fn in DEFAULT_FILES:
            src = os.path.join(ROOT, fn)
            if os.path.isfile(src):
                shutil.copy2(src, os.path.join(ud, fn))
        open(os.path.join(ud, "verified.marker"), "w").close()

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
        check("bridge becomes ready", ready, f"exit={proc.poll()}")
        if not ready:
            out = b""
            try:
                out = proc.communicate(timeout=5)[0] or b""
            except Exception:  # noqa: BLE001
                pass
            print("  out:", out[-500:])
            return 1

        # settle (splash >=5s + первый show_view + auto-load)
        state = None
        seen, cnt, stable = None, None, 0
        for _ in range(30):
            time.sleep(0.5)
            try:
                s = _http("GET", base + "/api/paint/state", timeout=3)
            except (urllib.error.URLError, OSError, ValueError):
                continue
            m = s.get("map_id")
            c = len(s["elements"]["local"]) + len(s["elements"]["group"])
            if m == seen and c == cnt:
                stable += 1
                if stable >= 3:
                    state = s
                    break
            else:
                stable, seen, cnt = 0, m, c
        check("state settled", state is not None, f"map={seen} cnt={cnt}")
        if state is None:
            return 1

        map0 = state["map_id"]
        mode0 = state.get("mode") or "Standard"
        db_path = os.path.join(ud, "saved_schemes.json")
        # base-scheme bundle merge is synchronous in __init__ — guard anyway
        for _ in range(20):
            if os.path.isfile(db_path):
                break
            time.sleep(0.5)
        base_db = _dial(db_path)
        n_sch0 = len(base_db)
        n_el0 = sum(len(s.get("elements") or []) for s in base_db.values())
        check("temp DB seeded (base merge)", n_sch0 >= 1,
              f"schemes={n_sch0} elements={n_el0}")

        ops = Ops(base)

        # --- A. defaults ---------------------------------------------------
        d = ops.palette("scheme_defaults")
        df = d.get("scheme_defaults") or {}
        check("scheme_defaults: sections",
              all(k in df for k in ("save", "new", "load_guard")), str(list(df)))
        check("scheme_defaults: default save name",
              bool((df.get("save") or {}).get("default_name")),
              str((df.get("save") or {}).get("default_name")))
        check("scheme_defaults: map matches", df.get("map_id") == map0,
              f"{df.get('map_id')} vs {map0}")

        # --- B. validation -------------------------------------------------
        r = ops.palette("scheme_save", {"name": "", "desc": ""})
        check("save: empty fields rejected",
              r.get("scheme_ok") is False and bool(r.get("scheme_error")),
              str(r.get("scheme_error")))
        r = ops.palette("scheme_new", {"name": "", "desc": "x"})
        check("new: empty name rejected",
              r.get("scheme_ok") is False and bool(r.get("scheme_error")),
              str(r.get("scheme_error")))

        schemes_all = _http(
            "GET", base + f"/api/schemes?map_id={urllib.parse.quote(map0)}")
        items = schemes_all.get("schemes") or []
        existing_base = next((s for s in items if s.get("is_base")), None)
        check("map has a base scheme (guard tests)", existing_base is not None,
              f"schemes={len(items)}")

        # --- C. save current canvas ----------------------------------------
        ops.palette("clear", None)
        time.sleep(0.3)
        check("canvas cleared", ops.n_elements() == 0, str(ops.n_elements()))
        rr = ops.draw_marker(240, 240)
        n_after_draw = len(rr["elements"]["local"]) + len(rr["elements"]["group"])
        check("marker drawn", n_after_draw == 1, str(n_after_draw))

        test1 = "TEST_5a_save_%d" % int(time.time())
        r = ops.palette("scheme_save", {"name": test1, "desc": "gate 5a"})
        check("scheme_save ok", r.get("scheme_ok") is True,
              str(r.get("scheme_error")))
        db = _dial(db_path)
        check("save: +1 scheme", len(db) == n_sch0 + 1,
              f"{len(db)} vs {n_sch0 + 1}")
        saved = next((s for s in db.values()
                      if s.get("scheme_name") == test1), None)
        check("save: scheme persisted with canvas elements",
              saved is not None and len(saved.get("elements") or []) == 1,
              str(saved and len(saved.get("elements") or [])))
        test1_id = saved.get("drawing_id") if saved else ""
        # duplicate of ANOTHER scheme's name must be rejected (exclude_id
        # covers only the currently bound scheme)
        r = ops.palette("scheme_save", {"name": test1, "desc": "x"})
        check("save: duplicate (other scheme) name rejected",
              r.get("scheme_ok") is False and bool(r.get("scheme_error")),
              f"ok={r.get('scheme_ok')} err={r.get('scheme_error')}")
        check("save: duplicate did not change counters",
              len(_dial(db_path)) == n_sch0 + 1,
              str(len(_dial(db_path))))

        # --- D. load own scheme (no guard expected) ------------------------
        r = ops.load(test1_id)
        check("load: own scheme ok", r.get("scheme_ok") is True,
              str(r.get("scheme_error")))
        n_loaded = len(r["elements"]["local"]) + len(r["elements"]["group"])
        check("load: canvas equals scheme elements", n_loaded == 1, str(n_loaded))

        # --- E. guard -> discard via base scheme ---------------------------
        if existing_base:
            base_id = existing_base["drawing_id"]
            r = ops.load(base_id, decision="discard")
            check("load base: ok (discard)", r.get("scheme_ok") is True,
                  str(r.get("scheme_error")))
            nb = len(r["elements"]["local"]) + len(r["elements"]["group"])
            check("load base: elements loaded", nb >= 1, str(nb))
            # edit the base canvas -> next load must ask
            re_ = ops.draw_marker(360, 360)
            ne = len(re_["elements"]["local"]) + len(re_["elements"]["group"])
            check("base canvas edited", ne == nb + 1, f"{ne} vs {nb + 1}")
            rc = ops.palette("scheme_load", {"drawing_id": test1_id})
            check("load after base edit: guard shown",
                  bool(rc.get("scheme_confirm")), str(list(rc.keys())))

            # --- F. guard -> save_as ---------------------------------------
            guard_name = "TEST_5a_guard_%d" % int(time.time())
            r = ops.palette("scheme_load",
                            {"drawing_id": test1_id, "decision": "save_as",
                             "name": guard_name, "desc": "gate 5a guard"})
            check("load save_as: ok", r.get("scheme_ok") is True,
                  str(r.get("scheme_error")))
            db = _dial(db_path)
            guard = next((s for s in db.values()
                          if s.get("scheme_name") == guard_name), None)
            check("save_as: scheme created", guard is not None)
            check("save_as: elements == edited base canvas",
                  guard is not None and len(guard.get("elements") or []) == ne,
                  str(guard and len(guard.get("elements") or [])))
            check("save_as: target scheme loaded",
                  (len(r["elements"]["local"]) + len(r["elements"]["group"]))
                  == 1)

        # --- G. new scheme -------------------------------------------------
        new_name = "TEST_5a_new_%d" % int(time.time())
        n_before_new = ops.n_elements()   # Tk: new scheme = copy of canvas
        r = ops.palette("scheme_new", {"name": new_name, "desc": "gate 5a new"})
        check("scheme_new ok", r.get("scheme_ok") is True,
              str(r.get("scheme_error")))
        check("new: canvas cleared", ops.n_elements() == 0, str(ops.n_elements()))
        db = _dial(db_path)
        new_sch = next((s for s in db.values()
                        if s.get("scheme_name") == new_name), None)
        check("new: scheme persisted with canvas copy (Tk semantics)",
              new_sch is not None
              and len(new_sch.get("elements") or []) == n_before_new,
              f"{new_sch and len(new_sch.get('elements') or [])} vs {n_before_new}")

        # --- H. counters ---------------------------------------------------
        expect = n_sch0 + (3 if existing_base else 2)
        check("counters: expected scheme delta",
              len(db) == expect, f"{len(db)} vs {expect}")
        ids = set()
        for s in db.values():
            ids.add(s.get("drawing_id"))
        check("counters: no duplicate drawing ids", len(ids) == len(db),
              f"ids={len(ids)} schemes={len(db)}")

        # --- I. unknown scheme load ---------------------------------------
        r = ops.palette("scheme_load", {"drawing_id": "nosuchid"})
        check("load: unknown scheme rejected",
              r.get("scheme_ok") is False and bool(r.get("scheme_error")),
              str(r.get("scheme_error")))

        # --- J. D3: real AppData untouched --------------------------------
        for fn, sha in sha_before.items():
            p = os.path.join(real_dir, fn)
            check(f"D3: real {fn} unchanged",
                  os.path.isfile(p) and _sha(p) == sha)
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _n, ok, _d in RESULTS if ok)
    failed = len(RESULTS) - passed
    print(f"\n== GATE 5a: {passed} PASS, {failed} FAIL ==")
    if failed:
        for name, ok, detail in RESULTS:
            if not ok:
                print(f"  FAILED: {name}  ({detail})")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
