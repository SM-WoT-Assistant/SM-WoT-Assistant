# web_bridge.py
"""Web UI bridge (Етап 2 міграції — docs/web-ui-migration.md).

Flask-сервер на 127.0.0.1 поверх WotAssistantHQ. Вмикається ТІЛЬКИ флагом
`--web` (main.py), tkinter-інтерфейс лишається активним. Read-only API:
жодного запису в схемні файли (D3 — дані в схемні файли пише лише Python).

Протокол: HTTP GET + SSE (/events). Відхилення від плану (15.11.2026):
WebSocket не використовується — у .venv-1 немає ws-бібліотеки, а спайк Етапу 1
виміряв HTTP POST round-trip 0.47 мс / 58.3 fps у реальній оболонці (тобто WS
для подій і подальших команд не потрібен); EventSource нативний у браузері.

Імпорт модуля — тільки stdlib + config: web_bridge імпортують main.py та
ui_manager.py на верхньому рівні, тому Flask і project-модулі ввозяться ЛЕНИВО
(всередині маршрутів/start). Експорт: emit() / start() / stop() / is_running().

Потокова модель: werkzeug make_server (threaded=True) у daemon-потоці.
Tk-стан (StringVar/BooleanVar, малювання) читається ТІЛЬКИ через run_on_main()
→ app.safe_execute() — той самий thread_queue, що й решта коду застосунку
(#2005: з фонового потоку не чіпаємо tkinter). emit() безпечний з будь-якого
потоку (queue.put_nowait) і миттєво нічого не робить, коли міст вимкнено.
"""
import json
import os
import queue
import re
import threading
import time
from typing import Any

import config

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8789
_SAFE_ID = re.compile(r"^[A-Za-z0-9_\-]+$")

_bridge = None
_bridge_lock = threading.Lock()


# --------------------------------------------------------------------------
# module-level API (викликається з main.py / ui_manager.py)
# --------------------------------------------------------------------------
def emit(event, data=None):
    """Queue an SSE event to all connected clients. Thread-safe, no-op if off."""
    b = _bridge
    if b is None:
        return
    b.broadcast({"event": event, "data": data, "ts": round(time.time(), 3)})


def start(app, host=None, port=None):
    """Start the bridge server (only when launched with --web). Returns bool."""
    global _bridge
    with _bridge_lock:
        if _bridge is not None:
            return False
        b = Bridge(app, host or DEFAULT_HOST, port or DEFAULT_PORT)
        _bridge = b
    ok = b.start()
    if not ok:
        with _bridge_lock:
            _bridge = None
    return ok


def stop():
    """Stop the bridge server (quit_app). Idempotent, safe when not running."""
    global _bridge
    with _bridge_lock:
        b, _bridge = _bridge, None
    if b is not None:
        b.shutdown()


def is_running():
    b = _bridge
    return bool(b and b.server is not None)


class Bridge:
    def __init__(self, app, host, port):
        self.app = app
        self.host = host
        self.port = int(port)
        self.server = None
        self._thread = None
        self._ready = threading.Event()
        self._failed = None
        self._subs = set()
        self._flask = self._build_flask()

    # ---- lifecycle -------------------------------------------------------
    def start(self):
        self._thread = threading.Thread(target=self._run, name="web-bridge", daemon=True)
        self._thread.start()
        if not self._ready.wait(10.0):
            print(f"[WEB] bridge start timeout on port {self.port}")
            return False
        if self._failed is not None:
            print(f"[WEB] bridge failed: {self._failed}")
            return False
        print(f"[WEB] bridge listening on http://{self.host}:{self.port}/ (--web)")
        return True

    def _run(self):
        try:
            from werkzeug.serving import make_server
            self.server = make_server(self.host, self.port, self._flask, threaded=True)
        except Exception as e:
            self._failed = e
            self._ready.set()
            return
        self._ready.set()
        try:
            self.server.serve_forever(poll_interval=0.2)
        finally:
            try:
                self.server.server_close()
            except Exception:
                pass

    def shutdown(self):
        s = self.server
        if s is not None:
            try:
                s.shutdown()
            except Exception:
                pass
        print(f"[WEB] bridge stopped (port {self.port})")

    # ---- Tk marshalling --------------------------------------------------
    def run_on_main(self, fn, timeout: float = 6.0) -> Any:
        """Run fn() on the Tk main thread via app.safe_execute; return its result."""
        box = {}
        done = threading.Event()

        def wrapper():
            try:
                box["v"] = fn()
            except Exception as e:
                box["e"] = e
            finally:
                done.set()

        self.app.safe_execute(wrapper)
        if not done.wait(timeout):
            raise TimeoutError("Tk main thread busy (safe_execute did not run)")
        if "e" in box:
            raise box["e"]
        return box.get("v")

    # ---- SSE -------------------------------------------------------------
    def broadcast(self, payload):
        line = "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"
        for q in list(self._subs):
            try:
                q.put_nowait(line)
            except queue.Full:
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
                try:
                    q.put_nowait(line)
                except queue.Full:
                    pass

    # ---- Flask routes ----------------------------------------------------
    def _build_flask(self):
        import logging
        from flask import Flask, Response, jsonify, request, send_file, send_from_directory, stream_with_context

        logging.getLogger("werkzeug").setLevel(logging.ERROR)
        web_dir = os.path.join(config.BASE_DIR, "web_ui")
        # static_url_path="" — web_ui/* віддається з кореня: /css/app.css, /js/app.js
        # (werkzeug safe_join робить traversal-захист; /api/* правила вагоміші за catch-all)
        flask_app = Flask("sm_wot_bridge", static_folder=web_dir, static_url_path="")
        bridge = self

        @flask_app.after_request
        def _cors(resp):
            # локальний міст; сторінка Етапу 3 servиться звідси ж (same-origin),
            # заголовок потрібен лише для dev-сторінок спайка на іншому порту
            resp.headers["Access-Control-Allow-Origin"] = "*"
            return resp

        @flask_app.get("/")
        def index():
            # Етап 3: корінь = додаткова сторінка; JSON-фолбек лишається,
            # якщо web_ui ще не зібрано у бандл (контракт гейту 2 не ламається)
            try:
                return send_from_directory(web_dir, "index.html")
            except Exception:
                return jsonify({
                    "service": "sm-wot-assistant bridge",
                    "stage": 3,
                    "endpoints": [
                        "GET /api/state", "GET /api/maps", "GET /api/map_image/<map_id>",
                        "GET /api/map_data/<map_id>", "GET /api/schemes",
                        "GET /api/paint/display_list", "GET /api/icons/<path>",
                        "GET /api/font/<name>", "GET /events (SSE)",
                    ],
                })

        # /api/state --------------------------------------------------------
        @flask_app.get("/api/state")
        def api_state():
            import firebase_identity
            app_ = bridge.app

            def read_vars():
                return {
                    "battle_mode": app_.selected_battle_mode.get(),
                    "classes": {k: bool(v.get()) for k, v in app_.selected_classes.items()},
                }

            try:
                vars_ = bridge.run_on_main(read_vars)
            except Exception as e:
                return jsonify({"error": str(e)}), 503
            try:
                identity = {
                    "registered": bool(firebase_identity.is_registered()),
                    "connected": bool(firebase_identity.is_connected()),
                    "nickname": firebase_identity.get_nickname() or "",
                }
            except Exception:
                identity = {"registered": False, "connected": False, "nickname": ""}
            return jsonify({
                "version": config.load_version(),
                "pid": os.getpid(),
                "view": getattr(app_, "active_view", ""),
                "map": getattr(app_, "current_map_eng", None),
                "mode": getattr(app_, "mode", ""),
                "group": getattr(app_, "active_group_id", "public"),
                "identity": identity,
                "battle_mode": vars_["battle_mode"],
                "classes": vars_["classes"],
            })

        # /api/maps ---------------------------------------------------------
        @flask_app.get("/api/maps")
        def api_maps():
            app_ = bridge.app

            def work():
                mode = app_.selected_battle_mode.get()
                # build_map_list — той самий фільтр, що й у UI (map_manager);
                # side effects (extractor_names/map_data) — дані, не віджети
                lst = list(app_.map_mgr.build_map_list(mode))
                return mode, lst

            try:
                mode, lst = bridge.run_on_main(work)
            except Exception as e:
                return jsonify({"error": str(e)}), 503
            custom = getattr(app_, "custom_names", None) or {}
            ext = getattr(app_, "extractor_names", None) or {}
            maps = [{"id": m, "name": custom.get(m) or ext.get(m) or m} for m in lst]
            return jsonify({"battle_mode": mode, "count": len(maps), "maps": maps})

        # /api/map_image/<map_id>?variant=comp7 -----------------------------
        @flask_app.get("/api/map_image/<map_id>")
        def api_map_image(map_id):
            if not _SAFE_ID.match(map_id):
                return jsonify({"error": "bad map id"}), 400
            fname = f"{map_id}_comp7.png" if request.args.get("variant") == "comp7" \
                else f"{map_id}.png"
            base = os.path.realpath(os.path.join(config.BASE_DIR, "extracted_maps"))
            path = os.path.realpath(os.path.join(base, fname))
            if not path.startswith(base + os.sep) or not os.path.isfile(path):
                return jsonify({"error": "map image not found"}), 404
            return send_file(path, mimetype="image/png")

        # /api/map_data/<map_id> -------------------------------------------
        @flask_app.get("/api/map_data/<map_id>")
        def api_map_data(map_id):
            if not _SAFE_ID.match(map_id):
                return jsonify({"error": "bad map id"}), 400
            base = os.path.realpath(os.path.join(config.BASE_DIR, "extracted_maps"))
            path = os.path.realpath(os.path.join(base, "map_data.json"))
            if not path.startswith(base + os.sep) or not os.path.isfile(path):
                return jsonify({"error": "map_data.json not found"}), 404
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as e:
                return jsonify({"error": f"read failed: {e}"}), 500
            entry = data.get(map_id)
            if not isinstance(entry, dict):
                return jsonify({"error": "map not in map_data"}), 404
            return jsonify(entry)

        # /api/schemes?map_id=&mode= ---------------------------------------
        @flask_app.get("/api/schemes")
        def api_schemes():
            import tactics_manager
            map_id = request.args.get("map_id", "")
            mode = request.args.get("mode", "") or None
            schemes = tactics_manager.list_schemes_from_db(config.SCHEMES_FILE, mode=mode)
            if map_id:
                schemes = [s for s in schemes if s.get("map_id") == map_id]
            fields = ("drawing_id", "map_id", "map_name", "battle_mode", "scheme_name",
                      "description", "source", "section", "is_base", "is_default",
                      "saved_at", "updated_at")
            out = []
            for s in schemes:
                item = {k: s.get(k) for k in fields}
                item["elements_count"] = len(s.get("elements") or [])
                out.append(item)
            return jsonify({"count": len(out), "schemes": out})

        # /api/paint/display_list?map_id= ----------------------------------
        @flask_app.get("/api/paint/display_list")
        def api_display_list():
            app_ = bridge.app
            map_id = request.args.get("map_id", "") or getattr(app_, "current_map_eng", None)
            if not map_id:
                return jsonify({"map_id": None, "local": [], "group": [],
                                "counts": {"local": 0, "group": 0}})

            def work():
                # collect_visible — вербатний той самий фільтр, що рендерить
                # redraw() (local = редаговані, group = read-only поверх)
                local, group = app_.painter.collect_visible(map_id)
                return local, group

            try:
                local, group = bridge.run_on_main(work)
            except Exception as e:
                return jsonify({"error": str(e)}), 503
            return jsonify({"map_id": map_id, "local": local, "group": group,
                            "counts": {"local": len(local), "group": len(group)}})

        # /api/icons/<path> ------------------------------------------------
        @flask_app.get("/api/icons/<path:rel>")
        def api_icons(rel):
            base = os.path.realpath(os.path.join(config.BASE_DIR, "extracted_icons"))
            path = os.path.realpath(os.path.join(base, rel))
            if not path.startswith(base + os.sep) or not os.path.isfile(path):
                return jsonify({"error": "icon not found"}), 404
            return send_file(path)

        # /api/font/<name> -------------------------------------------------
        _FONTS = {"xvmsymbol.ttf", "fontawesome-webfont.ttf"}

        @flask_app.get("/api/font/<name>")
        def api_font(name):
            if name not in _FONTS:
                return jsonify({"error": "unknown font"}), 404
            path = os.path.join(config.BASE_DIR, name)
            if not os.path.isfile(path):
                return jsonify({"error": "font file missing"}), 404
            return send_file(path, mimetype="font/ttf")

        # /events (SSE) -----------------------------------------------------
        @flask_app.get("/events")
        def events():
            q = queue.Queue(maxsize=128)
            bridge._subs.add(q)

            def gen():
                try:
                    yield "retry: 2000\n\n"
                    hello = json.dumps({
                        "event": "hello", "pid": os.getpid(),
                        "ts": round(time.time(), 3),
                    }, ensure_ascii=False)
                    yield "data: " + hello + "\n\n"
                    while True:
                        try:
                            line = q.get(timeout=15.0)
                        except queue.Empty:
                            yield ": ping\n\n"
                            continue
                        yield line
                finally:
                    bridge._subs.discard(q)

            return Response(stream_with_context(gen()), mimetype="text/event-stream",
                            headers={"Cache-Control": "no-cache",
                                     "X-Accel-Buffering": "no"})

        return flask_app
