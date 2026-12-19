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
import ctypes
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


# Deferred paint-save flush (web mode). Встановлює _install_web_mode;
# main.py викликає на quit/map change/battle — до того, як мод прочитає
# saved_schemes з диска. No-op поза web-режимом.
_PAINT_FLUSH = None


def flush_paint_saves():
    """Синхронно записати відкладені save (web mode). No-op поза web-режимом."""
    fn = _PAINT_FLUSH
    if fn is not None:
        try:
            fn()
        except Exception:
            pass


class _FakeEvent:
    """Стенд-ін для Tk event (Етап 4b): painter читає лише x/y/state/keycode."""
    __slots__ = ("x", "y", "state", "keycode", "keysym")

    def __init__(self, x=0, y=0, state=0, keycode=0, keysym=""):
        self.x = int(x)
        self.y = int(y)
        self.state = int(state)
        self.keycode = int(keycode)
        self.keysym = keysym


class _WebCanvasProxy:
    """Делегує реальному Tk-канвасу; winfo_width/height = логічний розмір
    веб-канваса. Через це геометрія painter (_img_rect, хіт-тести, пороги
    14/8/10 px) рахується в тих самих координатах, що й CSS px сторінки —
    конверсій координат JS↔Python немає (1:1)."""
    def __init__(self, real, w, h):
        object.__setattr__(self, "_real", real)
        object.__setattr__(self, "_w", int(w))
        object.__setattr__(self, "_h", int(h))

    def set_size(self, w, h):
        self._w, self._h = int(w), int(h)

    def winfo_width(self):
        return self._w

    def winfo_height(self):
        return self._h

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "_real"), name)


_SHELL_HWND = 0


def set_auto_shell(on=True):
    """Прапорець: shell запущений самим застосунком (Етап 8) ->
    закриття вікна = мінімізація в трей (а не restore Tk, як у dev)."""
    b = _bridge
    if b is not None:
        b.auto_shell = bool(on)


def _find_shell_hwnd():
    """HWND web-shell вікна. Пріоритет - зареєстрований shell'ом
    (POST /api/web/shell_hwnd); fallback - пошук за заголовком (dev)."""
    if _SHELL_HWND:
        try:
            if ctypes.windll.user32.IsWindow(_SHELL_HWND):
                return _SHELL_HWND
        except Exception:
            pass
    u = ctypes.windll.user32
    found = []
    try:
        EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p,
                                      ctypes.c_void_p)

        def _cb(hwnd, _lp):
            buf = ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(hwnd, buf, 256)
            if "spike a" in buf.value.lower():
                found.append(hwnd)
            return True

        u.EnumWindows(EnumProc(_cb), 0)
    except Exception:
        return 0
    return found[0] if found else 0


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
        self.auto_shell = False
        # Етап 4b: серіалізація paint-операцій (Flask threaded → порядок
        # press→drag→release має бути детермінованим) + seq від JS.
        self._paint_lock = threading.Lock()
        self._last_seq = -1
        self._last_payload = None
        self._last_drag_tk = None  # B1: остання drag-точка (Tk px) для preview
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
        # Web-mode paint install на першій ітерації mainloop (after(0) —
        # виклик із головного потоку main.py:__main__, до запуску mainloop).
        try:
            self.app.root.after(0, self._install_web_mode)
        except Exception as e:
            print(f"[WEB] schedule web-mode install failed: {e}")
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
        """SSE-кадр у стандартному форматі: 'event: <name>' + 'data: <дані>'.

        Root cause 03.12.2026: раніше кадр був 'data: {"event":...,"data":...}'
        БЕЗ рядка 'event:' — EventSource віддає такий кадр як тип 'message',
        тому addEventListener("paint"/"view"/"battle_*") НІКОЛИ не спрацьовував.
        Наслідок: Ctrl+Z робив undo на сервері (доведено 77→76), але браузер
        не отримував стан; так само не працювали view/battle події.
        Тепер 'data:' несе ГОЛИЙ payload (те, що чекають JS-слухачі)."""
        name = str(payload.get("event") or "message")
        data = payload.get("data", payload)
        line = ("event: " + name + "\n"
                + "data: " + json.dumps(data, ensure_ascii=False) + "\n\n")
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

    # ---- coordinate conversion (B-1, 24.11.2026) --------------------------
    # Клік іде з web stage (CSS px), а painter._img_rect() нормалізує через
    # app._map_img_rect — letterbox Tk-канваса. Різні розміри → зсув.
    # Конвертуємо на межі мосту: input web→Tk, preview Tk→web.
    # painter.py / mapview.js лишаються без правок (d2-паритет).
    def _web_letterbox(self):
        """Letterbox web stage — та сама формула, що mapview.js:imageRect
        та map_renderer.show_main_splash (grid_border=20)."""
        c = self.app.painter.canvas
        if not isinstance(c, _WebCanvasProxy):
            return None
        cw, ch = c.winfo_width(), c.winfo_height()
        sc = min(cw, ch) / 800.0
        border = max(5, int(20 * sc))
        size = min(cw, ch) - 2 * border
        if size <= 10:
            return None
        map_x = border
        if cw > ch:
            map_x = border + (cw - 2 * border - size) / 2.0
        return (float(map_x), float(border), float(size), float(size))

    def _tk_letterbox(self):
        """Letterbox Tk-канваса — те саме, що повертає painter._img_rect()."""
        r = getattr(self.app, "_map_img_rect", None)
        if r is None:
            return None
        return (float(r[0]), float(r[1]), float(r[2]), float(r[3]))

    def _web_to_tk(self, x, y):
        """web CSS px → Tk canvas px. Без листбокса (ще немає мапи) — identity."""
        web = self._web_letterbox()
        tk = self._tk_letterbox()
        if not web or not tk:
            return float(x), float(y)
        wx, wy, ws, _wh = web
        tx, ty, ts, _th = tk
        if ws <= 0 or ts <= 0:
            return float(x), float(y)
        u = (float(x) - wx) / ws
        v = (float(y) - wy) / ws
        return tx + u * ts, ty + v * ts

    def _tk_to_web(self, x, y):
        """Tk canvas px → web CSS px (зворотня для _web_to_tk)."""
        web = self._web_letterbox()
        tk = self._tk_letterbox()
        if not web or not tk:
            return float(x), float(y)
        wx, wy, ws, _wh = web
        tx, ty, ts, _th = tk
        if ws <= 0 or ts <= 0:
            return float(x), float(y)
        u = (float(x) - tx) / ts
        v = (float(y) - ty) / ts
        return wx + u * ws, wy + v * ws

    def _install_web_mode(self):
        """Головний потік (after(0)): геометрія + палітра + emit-обгортки.

        Нуль правок у painter.py/painting_palette.py — усе інстансно:
        - proxy-canvas: winfo_width/height = розмір веб-канваса (гейти
          _img_rect/хіт-тестів рахують у CSS px сторінки);
        - палітра 'normal' поза екраном: усі гейти painter перевіряють
          state != 'withdrawn' (on_press:678, _on_tool_hotkey:455,
          _on_delete_key:467, _on_alt_press:479) — withdrawn вимкнув би
          малювання; withdraw() патчимо в no-op, бо main.py:345/1014/1205
          та ui_manager:838/853 кликають його під час звичайної роботи;
        - _confirm_delete → True: Tk-модалка на прихованому вікні зависла би
          брідж; підтвердження робить HTML (context menu / CLEAR);
        - ctrl+z / ctrl+a йдуть через ГЛОБАЛЬНІ hotkeys (keyboard lib,
          main.py:2717-2718) — обгортаємо, щоб після них летів emit paint
          (інакше веб не дізнався б про зміну); JS їх НЕ дублює (подвійний
          undo).
        """
        app = self.app
        painter = app.painter
        palette = getattr(app, "drawing_palette", None)
        try:
            painter.canvas = _WebCanvasProxy(painter.canvas, 900, 600)
        except Exception as e:
            print(f"[WEB] proxy canvas failed: {e}")
        if palette is not None:
            try:
                palette.geometry("+-32000+-32000")
                palette.deiconify()
            except Exception as e:
                print(f"[WEB] palette off-screen failed: {e}")
            palette.withdraw = lambda *a, **k: None
        painter._confirm_delete = lambda label: True

        orig_undo = painter.ctrl_z_undo

        def _undo_emit(*a):
            r = orig_undo(*a)
            self._emit_paint()
            return r

        painter.ctrl_z_undo = _undo_emit

        orig_tsa = app._toggle_select_all

        def _tsa_emit(*a):
            r = orig_tsa(*a)
            self._emit_paint()
            return r

        app._toggle_select_all = _tsa_emit

        # 3A: Tk-вікно + оверлей ховаємо — web-shell володіє UI (інакше Tk
        # стоїть ПІД web-вікном і малює ту саму схему = «друга зсунута схема»).
        # Відновлення: POST /api/web/closed (shells.py events.closed).
        try:
            app._hidden_by_web = True
            app.root.withdraw()
            if getattr(app, "_po_win", None) is not None and app._po_win.winfo_exists():
                app._po_win.withdraw()
            print("[WEB] Tk main window withdrawn (web shell owns UI)")
        except Exception as e:
            print(f"[WEB] hide Tk failed: {e}")

        print("[WEB] web-mode paint installed (proxy canvas, palette off-screen)")
        # Lag fix 01.12.2026: on_release робив 2 sync-записи (~460ms) на
        # головному потоці → HTTP-відповідь release блокувалась → «малювання
        # з великою затримкою». Патчимо ІНСТАНСНО (painter.py = 0, інваріант
        # Stage 4b): save_drawings/_autosave_active_scheme коалесцуються в
        # один after(250); flush_paint_saves() — quit/зміна мапи/бій.
        _orig_save = painter.save_drawings
        _orig_auto = painter._autosave_active_scheme
        _box = {"timer": None, "dirty": False}

        def _do_flush():
            if _box["timer"] is not None:
                try:
                    app.root.after_cancel(_box["timer"])
                except Exception:
                    pass
                _box["timer"] = None
            # Тільки якщо щось реально відкладалось — інакше кожен quit
            # безумовним autosave міняв saved_schemes (Gate 2 D3 FAIL).
            if not _box["dirty"]:
                return
            _box["dirty"] = False
            _orig_save()
            _orig_auto()

        def _schedule(*_a, **_k):
            _box["dirty"] = True
            if _box["timer"] is not None:
                return
            try:
                _box["timer"] = app.root.after(250, _run)
            except Exception:
                # headless/тести без mainloop — синхронний fallback
                _do_flush()

        def _run():
            _box["timer"] = None
            if not _box["dirty"]:
                return
            _box["dirty"] = False
            _orig_save()
            _orig_auto()

        painter.save_drawings = lambda *a, **k: _schedule()
        painter._autosave_active_scheme = lambda *a, **k: _schedule()

        global _PAINT_FLUSH
        _PAINT_FLUSH = _do_flush

        # Stage 7 (08.12.2026): у web-режимі Tk-діалоги синку груп і довідки
        # не показуємо — шлемо SSE, модалки рендерить сторінка. Логіка
        # sync/deleted — у core-методах main (спільні з Tk-діалогами).
        def _web_group_sync(pending):
            try:
                items = [[str(p[0]),
                          str(p[1] if len(p) > 1 else ""),
                          str(p[2] if len(p) > 2 else ""),
                          config.MAP_NAMES_EN.get(
                              str(p[1] if len(p) > 1 else ""),
                              str(p[1] if len(p) > 1 else ""))]
                         for p in (pending or [])]
                emit("groups_sync", {"pending": items})
            except Exception as e:
                print(f"[WEB] groups_sync emit failed: {e}")

        def _web_group_deleted(deleted_ids):
            try:
                emit("groups_deleted",
                     {"ids": [str(x) for x in (deleted_ids or [])]})
            except Exception as e:
                print(f"[WEB] groups_deleted emit failed: {e}")

        if hasattr(app, "_show_group_sync_notification"):
            app._show_group_sync_notification = _web_group_sync
        if hasattr(app, "_show_group_deleted_notification"):
            app._show_group_deleted_notification = _web_group_deleted

        hm = getattr(app, "help_manager", None)
        if hm is not None:
            def _web_help(*_a, **_k):
                emit("help", {"open": True})
            hm.toggle_overlay = _web_help

    def _paint_preview(self):
        """Drag-прев'ю БЕЗ читання canvas-тегів (фікс 03.12.2026).

        Старий код брав canvas.coords("temp_line"), але для marker/arrow/brush
        temp_item — це ТЕГ, під яким _draw_temp_line створює БАГАТО пунктирних
        сегментів; Tk coords(tag) повертає лише ПЕРШИЙ сегмент → у браузері
        висіла тільки точка старту, повна лінія з'являлась аж на release.
        Компонуємо зі СТАНУ painter (painter.py = 0 правок):
          marker/arrow → start_x/start_y + остання drag-точка (_last_drag_tk);
          brush        → _brush_points (повна полілінія);
          text         → без прев'ю (як і раніше: одна точка не малюється).
        """
        app = self.app
        painter = app.painter
        palette = getattr(app, "drawing_palette", None)
        try:
            if not getattr(painter, "temp_item", None):
                return None
            tool = getattr(painter, "active_tool", None)
            if tool in ("marker", "arrow"):
                last = getattr(self, "_last_drag_tk", None)
                if last is None:
                    return None
                pts_tk = [float(painter.start_x), float(painter.start_y),
                          float(last[0]), float(last[1])]
            elif tool == "brush":
                bp = getattr(painter, "_brush_points", None) or []
                if len(bp) < 2:
                    return None
                pts_tk = [float(c) for p in bp for c in p]
            else:
                return None
            if len(pts_tk) < 4:
                return None
            # B-1: input конвертувався web→Tk, прев'ю повертати у web
            out = []
            for i in range(0, len(pts_tk), 2):
                wx, wy = self._tk_to_web(pts_tk[i], pts_tk[i + 1])
                out.extend((wx, wy))
            return {
                "pts": out,
                "tool": tool,
                "color": getattr(palette, "current_color", None)
                or getattr(painter, "default_color", "#00ff00"),
                "thickness": int(getattr(painter, "_thickness", 3)),
            }
        except Exception:
            return None

    def _paint_payload(self):
        """Повний paint-стан (головний потік): elements + preview + palette.

        Один payload і у відповідь HTTP, і в SSE 'paint' — JS застосовує
        його одним шляхом (applyPaint)."""
        app = self.app
        painter = app.painter
        palette = getattr(app, "drawing_palette", None)
        map_id = getattr(app, "current_map_eng", None)
        local, group = painter.collect_visible(map_id) if map_id else ([], [])
        preview = self._paint_preview()
        pal = {
            "tool": getattr(painter, "active_tool", None),
            "tool_code": getattr(palette, "_active_tool_code", None) if palette else None,
            "color": (getattr(palette, "current_color", None) if palette
                      else None) or getattr(painter, "default_color", "#00ff00"),
            "thickness": int(getattr(painter, "_thickness", 3)),
            "size": 1.0,
            "text": "",
            "select_all": bool(painter.select_all_active()),
            "multi_sel": sorted(getattr(painter, "_multi_sel", set()) or []),
            "edit_idx": int(getattr(painter, "_editing_idx", -1)),
            "in_edit": False,
            "edit": None,
        }
        if palette is not None:
            try:
                pal["size"] = float(palette._size_var.get())
                pal["text"] = palette.text_var.get()
                pal["in_edit"] = bool(palette.is_in_edit_mode())
                obj = getattr(palette, "_edit_obj", None)
                if obj is not None:
                    pal["edit"] = {
                        "type": obj.get("type"),
                        "text": obj.get("text", ""),
                        "color": obj.get("color"),
                        "thickness": obj.get("thickness", pal["thickness"]),
                        "scale": obj.get("scale", 1.0),
                        "modes": list(obj.get("modes") or []),
                        "classes": list(obj.get("classes") or []),
                        "arrow_start": bool(obj.get("arrow_start")),
                        "arrow_end": bool(obj.get("arrow_end")),
                    }
            except Exception:
                pass
        # Маркер виділення (03.12.2026): браузер малює точки-маніпулятори на
        # опорних точках ВИДІЛЕНОГО елемента (не рамку навколо об'єкта).
        # ЄДИНЕ джерело правди — identity-гард у _selection_payload.
        sel = self._selection_payload(map_id, local)
        return {
            "map_id": map_id,
            "mode": app.selected_battle_mode.get(),
            "elements": {"local": local, "group": group},
            "preview": preview,
            "palette": pal,
            "sel": sel,
            "linked": self._linked_payload(),
            # клієнт адаптує свій лічильник seq (сторінковий reload / нова
            # вкладка стартує з 0 — без цього всі події падали б у duplicate)
            "last_seq": int(self._last_seq),
        }

    def _linked_payload(self):
        """Linked (downloaded) schemes of the active group — Stage 5e.
        Mirror of painting_palette._refresh_linked_schemes_list: filter by
        active_group, sid = "{gid}__{did}", hidden from
        painter._hidden_download_schemes. Read on the Tk main thread only
        (called inside _paint_payload)."""
        import config
        app = self.app
        painter = app.painter
        active = getattr(app, "active_group_id", None)
        hidden = getattr(painter, "_hidden_download_schemes", set())
        out = []
        for did, gs in (getattr(painter, "_group_schemes", {}) or {}).items():
            if not isinstance(gs, dict):
                continue
            if active and gs.get("group_id") != active:
                continue
            gid_ = gs.get("group_id", "")
            sid = f"{gid_}__{did}"
            map_id = gs.get("map_id", "")
            out.append({
                "sid": sid,
                "group_id": gid_,
                "drawing_id": did,
                "map_id": map_id,
                "map_name": config.MAP_NAMES_EN.get(map_id, map_id),
                "updated_at": (gs.get("updated_at") or "")[:10],
                "hidden": sid in hidden,
            })
        return out

    def _linked_hide_web(self, app, pal, value):
        """Toggle hidden flag of a linked scheme — Stage 5e. Mirror of the
        checkbox in painting_palette._refresh_linked_schemes_list (set +
        _save_group_schemes_to_cache; like Tk, the flag is persisted state,
        rendering stays unchanged)."""
        sid = str((value or {}).get("sid") or "")
        if not sid:
            return {"linked_error": "bad_sid"}
        hidden = app.painter._hidden_download_schemes
        if bool((value or {}).get("hidden")):
            hidden.add(sid)
        else:
            hidden.discard(sid)
        app._save_group_schemes_to_cache()
        return {}

    def _apply_endpoint(self, which, xt, yt):
        """Перетягування ОДНІЄЇ опорної точки виділеного елемента (Phase 3).

        Головний потік (виклик з run_on_main). Ціль — painter._editing_idx:
        marker/arrow → start/end; brush → first/last; text/POI → pt (єдина).
        Змінюється ЛИШЕ ця точка, решта координат — байт-у-байт як були.
        Undo — наявний формат ("move", ...) → painter.py лишається diff=0.
        """
        app = self.app
        painter = app.painter
        map_id = getattr(app, "current_map_eng", None)
        idx = int(getattr(painter, "_editing_idx", -1))
        if not map_id or idx < 0:
            return False
        objs = painter.drawings.get(map_id) or []
        if idx >= len(objs):
            return False
        obj = objs[idx]
        coords = list(obj.get("coords") or [])
        org_x, org_y, cw, ch = painter._img_rect()
        if cw < 10 or ch < 10 or len(coords) < 2:
            return False
        nx = min(max((float(xt) - org_x) / cw, 0.0), 1.0)
        ny = min(max((float(yt) - org_y) / ch, 0.0), 1.0)
        if which in ("start", "first") or (which == "pt" and len(coords) < 4):
            coords[0], coords[1] = nx, ny
        elif which in ("end", "last") and len(coords) >= 4:
            coords[-2], coords[-1] = nx, ny
        elif which == "pt":
            coords[0], coords[1] = nx, ny
        else:
            return False
        prev_norm = obj.get("norm")
        painter._undo_stack.append(("move", map_id, idx, {
            "coords": list(obj.get("coords") or []),
            "class_icon_coords": [],
            "text_coords": [],
            "had_norm": prev_norm,
        }))
        obj["coords"] = coords
        obj["norm"] = "img"
        painter.redraw()
        painter.save_drawings()  # у web-режимі — debounced інстанс-патч
        painter._autosave_active_scheme()
        return True

    def _selection_payload(self, map_id, local):
        """sel для виділеного елемента — ЛИШЕ за identity з palette._edit_obj.

        Фікс 04.12.2026: `sel` визначався лише за `_editing_idx`, а «режим
        редагування» живе в `palette._edit_obj`; ghost/зміщений індекс давав
        крапки виділення на «сусідньому» елементі.
        """
        palette = getattr(self.app, "drawing_palette", None)
        painter = self.app.painter
        try:
            idx = int(getattr(painter, "_editing_idx", -1))
            edit_obj = getattr(palette, "_edit_obj", None) if palette else None
            if (idx >= 0 and map_id and edit_obj is not None
                    and palette.is_in_edit_mode()):
                objs = painter.drawings.get(map_id) or []
                if idx < len(objs) and objs[idx] is edit_obj:
                    el = objs[idx]
                    coords = el.get("coords") or []
                    vis_i = next((i for i, v in enumerate(local) if v is el),
                                 None)
                    if len(coords) >= 2 and vis_i is not None:
                        return {"type": el.get("type"),
                                "coords": [float(c) for c in coords],
                                # індекс у visible-списку (local+group) —
                                # для локального перетягування крапки (Phase 3)
                                "i": int(vis_i)}
        except Exception:
            pass
        return None

    def _scheme_defaults(self, app_):
        """Дефолти для веб-модалок схем (Етап 5a): save / new / load-guard."""
        es = getattr(app_, '_editing_scheme', None)
        map_id = app_.current_map_eng or ""
        map_name = config.MAP_NAMES_EN.get(map_id, map_id) if map_id else ""
        mode_save = app_.scheme_save_mode() if map_id else ""
        mode_ui = app_.selected_battle_mode.get()
        return {
            "scheme_defaults": {
                "map_id": map_id,
                "save": {
                    "default_name": (es.get("name") if es and es.get("name")
                                     else (f"{map_name} [{mode_save}]" if map_id else "")),
                    "exclude_id": (es.get("drawing_id")
                                   if es and es.get("drawing_id") else None),
                    "has_drawings": (bool(app_.painter.drawings.get(map_id))
                                     if map_id else False),
                    "mode": mode_save,
                },
                "new": {
                    "default_name": f"{map_name} [{mode_ui}]" if map_id else "",
                    "mode": mode_ui,
                },
                "load_guard": {
                    "default_name": (f"{es.get('name')} (edited)"
                                     if es and es.get("name") else ""),
                    "orig_base_name": (es.get("name")
                                       if es and es.get("name") else ""),
                    "exclude_id": (es.get("drawing_id")
                                   if es and es.get("drawing_id") else None),
                },
            }
        }

    def _scheme_save_web(self, app_, pal, value):
        """action=scheme_save: зберегти поточний канвас (без Tk-діалогу)."""
        name = str(value.get("name", "")).strip()
        desc = str(value.get("desc", "")).strip()
        es = getattr(app_, '_editing_scheme', None)
        exclude_id = es.get("drawing_id") if es and es.get("drawing_id") else None
        err = pal._validate_scheme_name_desc(name, desc, exclude_id=exclude_id)
        if err:
            return {"scheme_ok": False, "scheme_error": err}
        ok, text = pal._save_scheme_named(name, desc)
        return {"scheme_ok": bool(ok),
                "scheme_error": (None if ok else (text or "Save failed"))}

    def _scheme_new_web(self, app_, pal, value):
        """action=scheme_new: нова схема (без Tk-діалогу)."""
        name = str(value.get("name", "")).strip()
        desc = str(value.get("desc", "")).strip()
        err = pal._validate_scheme_name_desc(name, desc)
        if err:
            return {"scheme_ok": False, "scheme_error": err}
        ok, text = app_._new_scheme_named(name, desc)
        if not ok:
            return {"scheme_ok": False,
                    "scheme_error": text or "Failed to save scheme"}
        return {"scheme_ok": True}

    def _scheme_load_web(self, app_, pal, value):
        """action=scheme_load: завантажити схему з Tk-гвардами.

        decision: "" (перший виклик) | "discard" | "save_as" | "cancel".
        Перший виклик, що впирається в гвард, повертає scheme_confirm —
        JS показує модалку і повторює з decision.
        """
        import tactics_manager
        drawing_id = str(value.get("drawing_id") or "")
        decision = str(value.get("decision") or "")
        try:
            db = tactics_manager._load_db(config.SCHEMES_FILE)
        except Exception as e:
            return {"scheme_ok": False, "scheme_error": str(e)}
        scheme = db.get(drawing_id)
        if not scheme:
            return {"scheme_ok": False, "scheme_error": "Unknown scheme"}
        if decision == "cancel":
            return {"scheme_ok": False, "scheme_cancelled": True}
        if decision == "save_as":
            name = str(value.get("name") or "").strip()
            desc = str(value.get("desc") or "").strip()
            es = getattr(app_, '_editing_scheme', None)
            exclude_id = es.get("drawing_id") if es and es.get("drawing_id") else None
            orig = es.get("name") if es and es.get("name") else ""
            err = pal._validate_scheme_name_desc(
                name, desc, exclude_id=exclude_id,
                force_new_name=True, orig_base_name=orig)
            if err:
                out = {"scheme_ok": False, "scheme_error": err}
                guard = self._scheme_defaults(app_)["scheme_defaults"]["load_guard"]
                out["scheme_confirm"] = guard
                return out
            ok, text = pal._save_scheme_named(name, desc)
            if not ok:
                return {"scheme_ok": False,
                        "scheme_error": text or "Save failed"}
            # mirror _show_save_or_discard_dialog.on_save: bind editing scheme
            app_._editing_scheme = {
                "name": name, "desc": desc,
                "map_id": app_.current_map_eng, "is_base": False,
                "battle_mode": app_.scheme_save_mode()}
            loaded = app_._scheme_load_core(scheme, ask_confirm=lambda: True)
            return {"scheme_ok": bool(loaded)}
        need = {"v": False}

        def _ask():
            need["v"] = True
            return decision == "discard"

        loaded = app_._scheme_load_core(scheme, ask_confirm=_ask)
        out = {"scheme_ok": bool(loaded)}
        if not loaded and need["v"]:
            out["scheme_confirm"] = \
                self._scheme_defaults(app_)["scheme_defaults"]["load_guard"]
        return out

    def _community_items(self, include_elements=False):
        """Public + user-group schemes for the web download dialog.

        Stage 5c: fetching (requests) runs in the CALLER thread; only pure
        data is touched apart from a read-only app._cached_groups lookup.
        """
        import firebase_drawings
        import firebase_groups
        import painting_palette
        public = firebase_drawings.get_all_schemes() or {}
        groups_schemes = {}
        try:
            for gid in (firebase_groups.get_user_groups() or []):
                if gid == firebase_groups.PUBLIC_GROUP_ID:
                    continue
                groups_schemes[gid] = firebase_groups.get_group_schemes(gid) or {}
        except Exception:
            groups_schemes = {}
        app_ = self.app
        group_names = {firebase_groups.PUBLIC_GROUP_ID: "Public"}
        for gid, ginfo in (getattr(app_, "_cached_groups", {}) or {}).items():
            if isinstance(ginfo, dict):
                group_names[gid] = ginfo.get("name", gid)
            else:
                group_names[gid] = gid
        items = painting_palette.build_community_items(
            public, groups_schemes, group_names)
        if not include_elements:
            for it in items:
                it.pop("elements", None)
        return items

    def _paint_moved_delta(self):
        """Slim-дельта РУХУ елемента(ів) — 04.12.2026.

        Повний payload на кожен drag (24 КБ, p50 76 мс) не давав реального
        часу — браузер відставав від курсора. Віддаємо лише переміщені
        coords (visible-індекси за identity) + sel; клієнт патчить st.els.
        """
        app = self.app
        painter = app.painter
        map_id = getattr(app, "current_map_eng", None)
        moved = []
        local = []
        if map_id:
            objs = painter.drawings.get(map_id) or []
            drag = getattr(painter, "move_drag", None) or {}
            if drag.get("group"):
                targets = [i for i, _o in drag["group"]]
            elif drag.get("index") is not None:
                targets = [drag["index"]]
            else:
                targets = []
            target_ids = set()
            for t_i in targets:
                if isinstance(t_i, int) and 0 <= t_i < len(objs):
                    target_ids.add(id(objs[t_i]))
            if target_ids:
                local, _group = painter.collect_visible(map_id)
                for j, el in enumerate(local):
                    if id(el) in target_ids:
                        item = {"i": j,
                                "coords": [float(c)
                                           for c in (el.get("coords") or [])]}
                        tc = el.get("text_coords")
                        if tc:
                            item["text_coords"] = [float(c) for c in tc]
                        moved.append(item)
        return {"moved": moved,
                "sel": self._selection_payload(map_id, local),
                "last_seq": int(self._last_seq)}

    def _emit_paint(self):
        """SSE 'paint' (головний потік — викликається з emit-обгорток)."""
        try:
            payload = self._paint_payload()
        except Exception:
            return
        self.broadcast({"event": "paint", "data": payload,
                        "ts": round(time.time(), 3)})

    def _broadcast_paint(self, payload):
        """SSE 'paint' з будь-якого потоку (payload уже зібрано)."""
        self.broadcast({"event": "paint", "data": payload,
                        "ts": round(time.time(), 3)})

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

        # /api/tactics/export_current --------------------------------------
        @flask_app.get("/api/tactics/export_current")
        def api_tactics_export_current():
            map_id = (request.args.get("map_id", "")
                      or getattr(bridge.app, "current_map_eng", None))

            def work():
                import tactics_manager
                app_ = bridge.app
                name = app_.translate_map_name(map_id) if map_id else ""
                data = tactics_manager.build_export_current(
                    map_id, name, app_.painter.drawings)
                return {"map_id": map_id, "map_name": name, "data": data}

            try:
                r = bridge.run_on_main(work)
            except Exception as e:
                return jsonify({"error": str(e)}), 503
            if r["data"] is None:
                return jsonify({"error": "no drawings"}), 404
            safe = re.sub(r'[\\/:*?"<>|]+', "_", r["map_name"] or (map_id or "map"))
            safe = (safe or "map")[:60]
            return jsonify({"filename": safe + ".json", "data": r["data"]})

        # /api/tactics/export_all ------------------------------------------
        @flask_app.get("/api/tactics/export_all")
        def api_tactics_export_all():
            def work():
                import tactics_manager
                return tactics_manager.build_export_all(
                    bridge.app.painter.drawings)

            try:
                data = bridge.run_on_main(work)
            except Exception as e:
                return jsonify({"error": str(e)}), 503
            if data is None:
                return jsonify({"error": "no drawings"}), 404
            return jsonify({"filename": "all_maps.json", "data": data})

        # /api/tactics/import ----------------------------------------------
        @flask_app.post("/api/tactics/import")
        def api_tactics_import():
            d = request.get_json(silent=True) or {}
            content = d.get("content")
            decision = str(d.get("decision") or "")
            if not isinstance(content, str) or not content.strip():
                return jsonify({"import_ok": False,
                                "import_error": "empty file"})
            try:
                payload_in = json.loads(content)
            except ValueError as e:
                return jsonify({"import_ok": False,
                                "import_error": "invalid JSON: %s" % e})
            if decision == "cancel":
                return jsonify({"import_ok": False,
                                "import_cancelled": True})
            with bridge._paint_lock:
                def work():
                    import tactics_manager
                    app_ = bridge.app
                    map_id = getattr(app_, "current_map_eng", None)
                    map_name = (app_.translate_map_name(map_id)
                                if map_id else "")
                    parsed = tactics_manager.parse_import_unified(
                        payload_in, map_id, app_.painter.drawings)
                    if not parsed.get("ok"):
                        out = {"import_ok": False,
                               "import_error": parsed.get("error")
                               or "Invalid file format"}
                    elif decision in ("replace", "merge"):
                        ok, result = tactics_manager.apply_import_unified(
                            parsed, app_.painter.drawings, map_id,
                            decision == "replace")
                        if ok:
                            app_.painter.save_drawings()
                            app_.painter.redraw()
                        out = {"import_ok": bool(ok),
                               "import_result": result}
                    else:
                        preview = {"kind": parsed["kind"]}
                        if parsed["kind"] == "all":
                            preview.update({
                                "info": parsed["info"],
                                "src_maps": parsed["src_maps"],
                                "src_items": parsed["src_items"],
                                "dst_maps": parsed["dst_maps"],
                                "dst_items": parsed["dst_items"],
                                "choice_msg": "Replace all or merge?",
                                "mismatch": False,
                            })
                        else:
                            preview.update({
                                "src_map_id": parsed.get("map_id"),
                                "src_map_name": parsed.get("map_name"),
                                "dst_map": map_name or (map_id or ""),
                                "items": len(parsed.get("drawings") or []),
                                "choice_msg": "Replace or merge?",
                                "mismatch": bool(
                                    parsed.get("map_id")
                                    and parsed.get("map_id") != map_id),
                            })
                        out = {"import_ok": False,
                               "import_preview": preview}
                    payload = bridge._paint_payload()
                    payload.update(out)
                    return payload

                try:
                    payload = bridge.run_on_main(work)
                except Exception as e:
                    return jsonify({"import_error": str(e)}), 503
            return jsonify(payload)

        # /api/community/schemes -------------------------------------------
        @flask_app.get("/api/community/schemes")
        def api_community_schemes():
            try:
                items = bridge._community_items(include_elements=False)
            except Exception as e:
                return jsonify({"error": str(e)}), 503
            return jsonify({"count": len(items), "schemes": items})

        # /api/community/download ------------------------------------------
        @flask_app.post("/api/community/download")
        def api_community_download():
            d = request.get_json(silent=True) or {}
            scheme_id = str(d.get("scheme_id") or "")
            action = str(d.get("action") or "")
            if action not in ("replace", "add", "save_pc"):
                return jsonify({"download_ok": False,
                                "download_error": "bad action"}), 400
            if not scheme_id:
                return jsonify({"download_ok": False,
                                "download_error": "missing scheme_id"}), 400
            try:
                items = bridge._community_items(include_elements=True)
            except Exception as e:
                return jsonify({"download_ok": False,
                                "download_error": str(e)}), 503
            item = next((it for it in items
                         if it.get("scheme_id") == scheme_id), None)
            if item is None:
                return jsonify({"download_ok": False,
                                "download_error": "unknown scheme"}), 404
            map_id = item.get("map_id", "")
            map_name = config.MAP_NAMES_EN.get(
                map_id, item.get("map_name", map_id))
            if action == "save_pc":
                safe = re.sub(r'[\\/:*?"<>|]+', "_",
                              map_name or map_id or "scheme")
                data = (item.get("elements", {})
                        if map_id == "all_maps"
                        else item.get("elements", []))
                with bridge._paint_lock:
                    payload = bridge.run_on_main(bridge._paint_payload)
                payload.update({
                    "download_ok": True,
                    "download_file": {
                        "filename": (safe or "scheme")[:60] + "_scheme.json",
                        "data": data,
                    },
                })
                return jsonify(payload)
            with bridge._paint_lock:
                def work():
                    app_ = bridge.app
                    pal = getattr(app_, "drawing_palette", None)
                    if pal is None:
                        raise RuntimeError("drawing_palette missing")
                    res = pal.apply_download_choice(item, action)
                    payload = bridge._paint_payload()
                    payload.update({"download_ok": bool(res.get("ok")),
                                    "download_linked": bool(res.get("linked"))})
                    return payload

                try:
                    payload = bridge.run_on_main(work)
                except Exception as e:
                    return jsonify({"download_ok": False,
                                    "download_error": str(e)}), 503
            return jsonify(payload)

        # /api/paint/publish_info ------------------------------------------
        @flask_app.get("/api/paint/publish_info")
        def api_paint_publish_info():
            app_ = bridge.app

            def work():
                import config
                import firebase_identity
                p = app_.painter
                map_id = getattr(app_, "current_map_eng", None)
                active = getattr(app_, "active_group_id", "public")
                groups = getattr(app_, "_cached_groups", {}) or {}
                group = None
                if active and active != "public":
                    ginfo = groups.get(active)
                    if not isinstance(ginfo, dict):
                        ginfo = {}
                    group = {
                        "id": active,
                        "name": ginfo.get("name", "?"),
                        "role": ginfo.get("role", ""),
                    }
                return {
                    "registered": bool(firebase_identity.is_registered()),
                    "map_id": map_id,
                    "map_name": (config.MAP_NAMES_EN.get(map_id, map_id)
                                 if map_id else ""),
                    "count_map": (len(p.drawings.get(map_id) or [])
                                  if map_id else 0),
                    "count_all": sum(1 for v in p.drawings.values()
                                     if isinstance(v, list) and len(v) > 0),
                    "group": group,
                }

            with bridge._paint_lock:
                try:
                    info = bridge.run_on_main(work)
                except Exception as e:
                    return jsonify({"error": str(e)}), 503
            return jsonify(info)

        # /api/paint/publish  {scope: map|all, description} ----------------
        @flask_app.post("/api/paint/publish")
        def api_paint_publish():
            from painting_palette import (publish_group_scope,
                                          publish_public_scope)
            d = request.get_json(silent=True) or {}
            scope = str(d.get("scope") or "")
            desc = str(d.get("description") or "").strip()
            if scope not in ("map", "all"):
                return jsonify({"publish_ok": False,
                                "publish_error": "bad_scope"}), 400
            if not desc:
                return jsonify({"publish_ok": False,
                                "publish_error": "desc_required"}), 400
            app_ = bridge.app

            def plan():
                import firebase_groups
                import firebase_identity
                if not firebase_identity.is_registered():
                    return "register_first"
                active = getattr(app_, "active_group_id", "public")
                if active and active != firebase_groups.PUBLIC_GROUP_ID:
                    ginfo = (getattr(app_, "_cached_groups", {}) or {}
                             ).get(active)
                    if not isinstance(ginfo, dict):
                        ginfo = {}
                    if ginfo.get("role", "") != "officer":
                        return "not_officer"
                    return "group"
                return "public"

            with bridge._paint_lock:
                try:
                    target = bridge.run_on_main(plan)
                except Exception as e:
                    return jsonify({"publish_ok": False,
                                    "publish_error": str(e)}), 503
            if target in ("register_first", "not_officer"):
                return jsonify({"publish_ok": False,
                                "publish_error": target}), 403
            # переклад опису (мережа — у потоці Flask, як у Tk після OK)
            try:
                from deep_translator import GoogleTranslator
                desc_en = GoogleTranslator(source='auto',
                                           target='en').translate(desc) or desc
            except Exception:
                desc_en = desc
            # дублікат для однієї мапи — дзеркало
            # painting_palette._ask_publish_description (comment вже англ.)
            if scope == "map":
                map_id = getattr(app_, "current_map_eng", None)
                if map_id:
                    try:
                        import firebase_reporter
                        import requests
                        r = requests.get(
                            firebase_reporter._rtdb_url("schemes.json"),
                            timeout=10)
                        data = r.json() if r.status_code == 200 else None
                        if isinstance(data, dict):
                            for item in data.values():
                                if (isinstance(item, dict)
                                        and item.get("map_id") == map_id
                                        and item.get("comment", "")
                                        == desc_en):
                                    return jsonify({
                                        "publish_ok": False,
                                        "publish_error": "duplicate"}), 409
                    except Exception:
                        pass

            def work():
                if target == "group":
                    res = publish_group_scope(app_, app_.painter, scope,
                                              desc, desc_en)
                    if res.get("ok"):
                        gname = res.get("group_name", "?")
                        if res.get("mode") == "updated":
                            msg = f'Updated scheme for "{gname}"!'
                        else:
                            msg = f'Published to "{gname}"!'
                        return {"publish_ok": True, "publish_msg": msg,
                                "publish_target": "group"}
                    errg = str(res.get("error") or "publish_failed")
                    return {"publish_ok": False, "publish_error": errg,
                            "publish_msg": errg}
                ok, msg = publish_public_scope(app_, app_.painter, scope,
                                               desc_en, wait=True)
                if ok:
                    return {"publish_ok": True, "publish_msg": "Published!",
                            "publish_target": "public"}
                err = str(msg or "publish_failed")
                return {"publish_ok": False, "publish_error": err,
                        "publish_msg": err}

            with bridge._paint_lock:
                try:
                    res = bridge.run_on_main(work)
                except Exception as e:
                    return jsonify({"publish_ok": False,
                                    "publish_error": str(e)}), 503
            return jsonify(res)

        # /api/paint/base_info?drawing_id= ---------------------------------
        # Read-only base status of a saved scheme (Stage 5e). Local file only.
        @flask_app.get("/api/paint/base_info")
        def api_paint_base_info():
            import tactics_manager
            did = request.args.get("drawing_id", "").strip()
            if not did:
                return jsonify({"found": False,
                                "base_error": "no_drawing_id"}), 400
            try:
                db = tactics_manager._load_db(config.SCHEMES_FILE)
            except Exception as e:
                return jsonify({"found": False, "base_error": str(e)}), 503
            scheme = db.get(did)
            if not isinstance(scheme, dict):
                return jsonify({"found": False})
            return jsonify({
                "found": True,
                "drawing_id": did,
                "name": scheme.get("scheme_name", ""),
                "is_base": bool(scheme.get("is_base")),
                "admin": bool(getattr(bridge.app, "_admin_present", False)),
            })

        # /api/paint/base  {drawing_id, action: toggle|delete} --------------
        # toggle = main._toggle_scheme_base (admin-only is_base flip + RTDB
        # sync); delete = main._scheme_delete_core (confirm already shown by
        # the client, mirror of dark_confirmbox).
        @flask_app.post("/api/paint/base")
        def api_paint_base():
            import tactics_manager
            d = request.get_json(silent=True) or {}
            did = str(d.get("drawing_id") or "").strip()
            action = str(d.get("action") or "")
            if not did:
                return jsonify({"base_ok": False,
                                "base_error": "no_drawing_id"}), 400
            if action not in ("toggle", "delete"):
                return jsonify({"base_ok": False,
                                "base_error": "bad_action"}), 400
            app_ = bridge.app

            if action == "toggle":
                if not getattr(app_, "_admin_present", False):
                    return jsonify({"base_ok": False,
                                    "base_error": "admin_required"}), 403

                def work_toggle():
                    db = tactics_manager._load_db(config.SCHEMES_FILE)
                    if did not in db:
                        return None
                    app_._toggle_scheme_base(did)
                    db = tactics_manager._load_db(config.SCHEMES_FILE)
                    s = db.get(did) or {}
                    return {"is_base": bool(s.get("is_base")),
                            "name": s.get("scheme_name", "")}

                with bridge._paint_lock:
                    try:
                        res = bridge.run_on_main(work_toggle)
                    except Exception as e:
                        return jsonify({"base_ok": False,
                                        "base_error": str(e)}), 503
                if res is None:
                    return jsonify({"base_ok": False,
                                    "base_error": "not_found"}), 404
                return jsonify({"base_ok": True, "drawing_id": did, **res})

            # action == "delete"
            def work_delete():
                return app_._scheme_delete_core(did)

            with bridge._paint_lock:
                try:
                    res = bridge.run_on_main(work_delete)
                except Exception as e:
                    return jsonify({"base_ok": False,
                                    "base_error": str(e)}), 503
            if not res.get("ok"):
                err = res.get("error", "delete_failed")
                code = 404 if err == "not_found" else 403
                return jsonify({"base_ok": False, "base_error": err}), code
            return jsonify({"base_ok": True, "drawing_id": did,
                            "is_base": bool(res.get("is_base"))})

        # /api/groups -------------------------------------------------------
        # Group state for the topbar selector + token button (Stage 5e).
        # Cache-only (no network): the lazy invite-code fetch is action=token.
        def _groups_payload(app_):
            """{active_id, groups:[{id,label,role,invite_code}], token}.
            Викликати З main-потоку: label публічної групи — app.t
            (локалізація, як у ui_manager._refresh_group_selector)."""
            groups = []

            def _public_label():
                try:
                    return app_.t("ui", "public")
                except Exception:
                    return "Public"

            for gid, ginfo in (getattr(app_, "_cached_groups", {}) or {}).items():
                if not isinstance(ginfo, dict):
                    ginfo = {}
                label = (_public_label() if gid == "public"
                         else (ginfo.get("name") or gid))
                groups.append({"id": gid, "label": label,
                               "role": ginfo.get("role", ""),
                               "invite_code": ginfo.get("invite_code", "")})
            if not any(g["id"] == "public" for g in groups):
                groups.insert(0, {"id": "public", "label": _public_label(),
                                  "role": "member", "invite_code": ""})
            active = getattr(app_, "active_group_id", "public")
            token = None
            if active and active != "public":
                ginfo = (getattr(app_, "_cached_groups", {}) or {}).get(active)
                if not isinstance(ginfo, dict):
                    ginfo = {}
                token = {"role": ginfo.get("role", ""),
                         "code": ginfo.get("invite_code", "")}
            return {"active_id": active, "groups": groups, "token": token}

        @flask_app.get("/api/groups")
        def api_groups_get():
            import firebase_identity
            try:
                data = bridge.run_on_main(
                    lambda: _groups_payload(bridge.app), timeout=10.0)
            except Exception as e:
                return jsonify({"error": str(e)}), 503
            return jsonify({
                "registered": bool(firebase_identity.is_registered()),
                "connected": bool(firebase_identity.is_connected()),
                **data,
            })

        @flask_app.post("/api/groups")
        def api_groups_post():
            import firebase_groups
            import firebase_identity
            d = request.get_json(silent=True) or {}
            action = str(d.get("action") or "")
            app_ = bridge.app
            allowed = ("select", "create", "join", "manage_info", "kick",
                       "delete_scheme", "delete_group", "token")
            if action not in allowed:
                return jsonify({"group_ok": False,
                                "group_error": "bad_action"}), 400
            if action != "select" and not firebase_identity.is_registered():
                return jsonify({"group_ok": False,
                                "group_error": "register_first"}), 403

            def active_and_role():
                """Officer gate — mirror of painting_palette manage dialog."""
                active = getattr(app_, "active_group_id", None)
                if not active or active == firebase_groups.PUBLIC_GROUP_ID:
                    return None, None
                ginfo = (getattr(app_, "_cached_groups", {}) or {}).get(active)
                role = ginfo.get("role", "") if isinstance(ginfo, dict) else ""
                return active, role

            if action == "select":
                gid = str(d.get("group_id") or "")
                if not gid:
                    return jsonify({"group_ok": False,
                                    "group_error": "no_group_id"}), 400

                def work_select():
                    groups = getattr(app_, "_cached_groups", {}) or {}
                    if gid != firebase_groups.PUBLIC_GROUP_ID \
                            and gid not in groups:
                        return {"error": "unknown_group"}
                    # mirror ui_manager._on_group_select (group_id directly,
                    # combobox lookup replaced by the validated id)
                    app_.active_group_id = gid
                    app_.settings["active_group"] = gid
                    app_.save_settings()
                    if hasattr(app_, "ui_mgr"):
                        app_.ui_mgr._update_token_from_cache()
                    if getattr(app_, "active_view", None) == "maps":
                        if gid != firebase_groups.PUBLIC_GROUP_ID:
                            app_._start_group_sync()
                        else:
                            app_._stop_group_sync()
                        app_.map_mgr.load_map_list()
                        pal = getattr(app_, "drawing_palette", None)
                        if pal is not None:
                            try:
                                pal._refresh_linked_schemes_list()
                            except Exception:
                                pass
                        # current map filtered out → first available
                        # (mirror ui_manager.py:321-324)
                        vals = list(app_.map_selector["values"] or [])
                        cur = app_.map_var.get()
                        if vals and (not cur or cur not in vals):
                            app_.map_selector.current(0)
                            app_.on_map_select()
                    # gp — на main-потоку (label через app.t)
                    return {"payload": bridge._paint_payload(),
                            "gp": _groups_payload(app_)}

                with bridge._paint_lock:
                    try:
                        res = bridge.run_on_main(work_select, timeout=15.0)
                    except Exception as e:
                        return jsonify({"group_ok": False,
                                        "group_error": str(e)}), 503
                if res.get("error"):
                    return jsonify({"group_ok": False,
                                    "group_error": res["error"]}), 404
                bridge._last_payload = res["payload"]
                return jsonify({"group_ok": True, "active_id": gid,
                                **res.get("gp", {}),
                                **res["payload"]})

            if action == "create":
                name = str(d.get("name") or "").strip()
                desc = str(d.get("desc") or "").strip()
                if len(name) < 2:
                    return jsonify({"group_ok": False,
                                    "group_error": "name_too_short"}), 400

                def work_create():
                    gid, code = firebase_groups.create_group(name, desc)
                    if not gid:
                        return {"error": code or "create_failed"}
                    # Tk dialog calls only _refresh_group_selector (the cache
                    # itself refreshes in _refresh_identity_bar) — web does
                    # the full refresh so the new group appears immediately.
                    if hasattr(app_, "ui_mgr"):
                        app_.ui_mgr._refresh_identity_bar()
                    pal = getattr(app_, "drawing_palette", None)
                    if pal is not None:
                        try:
                            pal._refresh_linked_schemes_list()
                        except Exception:
                            pass
                    return {"gid": gid, "code": code,
                            "gp": _groups_payload(app_)}

                with bridge._paint_lock:
                    try:
                        res = bridge.run_on_main(work_create, timeout=20.0)
                    except Exception as e:
                        return jsonify({"group_ok": False,
                                        "group_error": str(e)}), 503
                if res.get("error"):
                    return jsonify({"group_ok": False,
                                    "group_error": res["error"]}), 409
                return jsonify({"group_ok": True, "gid": res["gid"],
                                "code": res["code"],
                                **res.get("gp", {})})

            if action == "join":
                code_in = str(d.get("code") or "").strip().upper()
                if len(code_in) < 3:
                    return jsonify({"group_ok": False,
                                    "group_error": "Enter a valid invite code"}), 400

                def work_join():
                    gid, name = firebase_groups.join_group(code_in)
                    if not gid:
                        return {"error": name or "invalid_code"}
                    if hasattr(app_, "ui_mgr"):
                        app_.ui_mgr._refresh_identity_bar()
                    pal = getattr(app_, "drawing_palette", None)
                    if pal is not None:
                        try:
                            pal._refresh_linked_schemes_list()
                        except Exception:
                            pass
                    return {"gid": gid, "name": name,
                            "gp": _groups_payload(app_)}

                with bridge._paint_lock:
                    try:
                        res = bridge.run_on_main(work_join, timeout=20.0)
                    except Exception as e:
                        return jsonify({"group_ok": False,
                                        "group_error": str(e)}), 503
                if res.get("error"):
                    return jsonify({"group_ok": False,
                                    "group_error": res["error"]}), 409
                return jsonify({"group_ok": True, "gid": res["gid"],
                                "name": res["name"],
                                **res.get("gp", {})})

            if action == "manage_info":
                active, role = active_and_role()
                if active is None:
                    return jsonify({"group_ok": False,
                                    "group_error": "not_active"}), 403
                if role != "officer":
                    return jsonify({"group_ok": False,
                                    "group_error": "not_officer"}), 403
                try:
                    gd = firebase_groups.get_group_info(active)
                except Exception as e:
                    return jsonify({"group_ok": False,
                                    "group_error": str(e)}), 503
                if not gd:
                    return jsonify({"group_ok": False,
                                    "group_error": "no_info"}), 404
                members = []
                for muid, minfo in (gd.get("members") or {}).items():
                    if not isinstance(minfo, dict):
                        continue
                    members.append({"uid": muid,
                                    "nickname": minfo.get("nickname", "?"),
                                    "role": minfo.get("role", "member")})
                schemes = []
                try:
                    gs = firebase_groups.get_group_schemes(active) or {}
                except Exception:
                    gs = {}
                import config as _cfg
                for sid, sdata in sorted(
                        gs.items(),
                        key=lambda x: (x[1] or {}).get("updated_at", "")
                        if isinstance(x[1], dict) else "",
                        reverse=True):
                    if not isinstance(sdata, dict):
                        continue
                    mid = sdata.get("map_id", "?")
                    schemes.append({
                        "sid": sid,
                        "map_id": mid,
                        "map_name": (sdata.get("map_name")
                                     or _cfg.MAP_NAMES_EN.get(mid, mid)),
                        "comment": (sdata.get("comment") or "")[:40],
                        "updated": (sdata.get("updated_at") or "")[:10],
                    })
                return jsonify({
                    "group_ok": True,
                    "name": gd.get("name", "?"),
                    "description": gd.get("description", ""),
                    "invite_code": gd.get("invite_code", ""),
                    "members": members,
                    "schemes": schemes,
                })

            if action == "kick":
                uid = str(d.get("uid") or "")
                if not uid:
                    return jsonify({"group_ok": False,
                                    "group_error": "no_uid"}), 400
                active, role = active_and_role()
                if active is None or role != "officer":
                    return jsonify({"group_ok": False,
                                    "group_error": "not_officer"}), 403
                ok = firebase_groups.leave_group(active, uid)
                if not ok:
                    return jsonify({"group_ok": False,
                                    "group_error": "leave_failed"}), 500
                return jsonify({"group_ok": True})

            if action == "delete_scheme":
                sid = str(d.get("sid") or "")
                if not sid:
                    return jsonify({"group_ok": False,
                                    "group_error": "no_sid"}), 400
                active, role = active_and_role()
                if active is None or role != "officer":
                    return jsonify({"group_ok": False,
                                    "group_error": "not_officer"}), 403
                ok = firebase_groups.delete_group_scheme(active, sid)
                firebase_groups.invalidate_group_schemes_cache(active)
                if not ok:
                    return jsonify({"group_ok": False,
                                    "group_error": "delete_failed"}), 500
                return jsonify({"group_ok": True})

            if action == "delete_group":
                active, role = active_and_role()
                if active is None:
                    return jsonify({"group_ok": False,
                                    "group_error": "not_active"}), 403
                if role != "officer":
                    return jsonify({"group_ok": False,
                                    "group_error": "not_officer"}), 403

                def work_delete_group():
                    ok = firebase_groups.delete_group(active)
                    if not ok:
                        return {"error": "delete_failed"}
                    # mirror painting_palette._show_manage_group_dialog's
                    # _delete_group: refresh selector + linked list, stop
                    # sync, active → Public, then the standard select flow
                    if hasattr(app_, "ui_mgr"):
                        app_.ui_mgr._refresh_identity_bar()
                    pal = getattr(app_, "drawing_palette", None)
                    if pal is not None:
                        try:
                            pal._refresh_linked_schemes_list()
                        except Exception:
                            pass
                    app_._stop_group_sync()
                    app_.active_group_id = firebase_groups.PUBLIC_GROUP_ID
                    if hasattr(app_, "ui_mgr"):
                        app_.ui_mgr._on_group_select()
                    return {"payload": bridge._paint_payload(),
                            "gp": _groups_payload(app_)}

                with bridge._paint_lock:
                    try:
                        res = bridge.run_on_main(work_delete_group,
                                                 timeout=20.0)
                    except Exception as e:
                        return jsonify({"group_ok": False,
                                        "group_error": str(e)}), 503
                if res.get("error"):
                    return jsonify({"group_ok": False,
                                    "group_error": res["error"]}), 500
                bridge._last_payload = res["payload"]
                return jsonify({"group_ok": True,
                                **res.get("gp", {}),
                                **res["payload"]})

            if action == "token":
                # lazy invite-code fetch — mirror ui_manager
                # _update_token_from_cache (cache first, get_group_info
                # only when the code is not cached yet)
                active, role = active_and_role()
                if active is None:
                    return jsonify({"group_ok": False,
                                    "group_error": "not_active"}), 403
                if role != "officer":
                    return jsonify({"group_ok": False,
                                    "group_error": "not_officer"}), 403
                groups = getattr(app_, "_cached_groups", {}) or {}
                ginfo = groups.get(active)
                if not isinstance(ginfo, dict):
                    ginfo = {}
                code = ginfo.get("invite_code", "")
                if not code:
                    try:
                        gd = firebase_groups.get_group_info(active)
                        code = (gd.get("invite_code", "") if gd else "")
                        if code and isinstance(groups.get(active), dict):
                            groups[active]["invite_code"] = code
                    except Exception:
                        code = ""
                if not code:
                    return jsonify({"group_ok": False,
                                    "group_error": "no_code"}), 404
                return jsonify({"group_ok": True, "code": code})

            return jsonify({"group_ok": False,
                            "group_error": "bad_action"}), 400

        # /api/view (Stage 6) ----------------------------------------------
        # Перемикання вью: тільки Tk show_view на головному потоці — він сам
        # випромінює SSE "view" (ui_manager.show_view → emit), JS лишає слухача.
        @flask_app.post("/api/view")
        def api_view():
            d = request.get_json(silent=True) or {}
            name = str(d.get("name") or "")
            if name not in ("maps", "ai_stats"):
                return jsonify({"ok": False, "error": "bad_view"}), 400
            app_ = bridge.app
            try:
                bridge.run_on_main(lambda: app_.ui_mgr.show_view(name))
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 503
            return jsonify({"ok": True, "name": name})

        # /api/setup/filters (Stage 6) --------------------------------------
        # Дані рядків фільтрів SETUP — ті самі модульні константи, що будують
        # Tk-кнопки (stats_ai.build_ai_ui): Tier (римські), Class, Nation+flag.
        @flask_app.get("/api/setup/filters")
        def api_setup_filters():
            try:
                return jsonify(bridge.app.stats_ai_module.collect_filters_json())
            except Exception as e:
                return jsonify({"error": str(e)}), 503

        # /api/setup/tiles?search=&tier=&class=&nation= (Stage 6) ------------
        # Плитки SETUP: фільтри/популярні танки/обрізка назв — ядро
        # stats_ai.collect_tiles_json (ті самі дані, що й Tk-грід).
        # Чисті читання даних → Flask-потік (патерн /api/schemes).
        @flask_app.get("/api/setup/tiles")
        def api_setup_tiles():
            def _csv(key):
                raw = request.args.get(key, "") or ""
                return [x.strip() for x in raw.split(",") if x.strip()]
            try:
                payload = bridge.app.stats_ai_module.collect_tiles_json(
                    search_q=request.args.get("search", "") or "",
                    tiers=_csv("tier"),
                    classes=_csv("class"),
                    nations=_csv("nation"),
                )
            except Exception as e:
                return jsonify({"error": str(e)}), 503
            return jsonify(payload)

        # /api/setup/tank/<tag> (Stage 6) -----------------------------------
        # Повна деталка танка (ТТХ, екіпірування, боєкомплект, екіпаж, field mods).
        # _collect_tank_data будує PhotoImage → обов'язково головний потік.
        @flask_app.get("/api/setup/tank/<tag>")
        def api_setup_tank(tag):
            app_ = bridge.app
            try:
                payload = bridge.run_on_main(
                    lambda: app_.stats_ai_module.collect_tank_detail_json(tag))
            except Exception as e:
                return jsonify({"error": str(e)}), 503
            return jsonify(payload)

        # ============= Stage 7: settings / identity / help / groups sync ====
        _SETTING_VARS = {
            "auto_window_size": "_auto_window_size_var",
            "auto_update": "auto_update_var",
            "launch_on_game_start": "_launch_on_game_start_var",
            "start_minimized": "_start_minimized_var",
            "close_with_game": "_close_with_game_var",
        }

        @flask_app.get("/api/settings")
        def api_settings():
            app_ = bridge.app

            def work():
                return {
                    "version": config.load_version(),
                    "wot_path": app_.settings.get("wot_path", "") or "",
                    "auto_window_size": bool(app_._auto_window_size_var.get()),
                    "auto_update": bool(app_.auto_update_var.get()),
                    "launch_on_game_start":
                        bool(app_._launch_on_game_start_var.get()),
                    "start_minimized":
                        bool(app_._start_minimized_var.get()),
                    "close_with_game":
                        bool(app_._close_with_game_var.get()),
                }

            try:
                return jsonify(bridge.run_on_main(work))
            except Exception as e:
                return jsonify({"error": str(e)}), 503

        @flask_app.post("/api/settings")
        def api_settings_set():
            d = request.get_json(silent=True) or {}
            app_ = bridge.app
            if d.get("action") == "pick_wot_path":
                # нативний діалог Tk (окреме вікно) — не блокуємо Flask
                try:
                    bridge.run_on_main(
                        lambda: app_.root.after(0, app_.ask_wot_path))
                except Exception as e:
                    return jsonify({"ok": False, "error": str(e)}), 503
                return jsonify({"ok": True})
            key = str(d.get("key") or "")
            attr = _SETTING_VARS.get(key)
            if not attr:
                return jsonify({"ok": False, "error": "bad_key"}), 400

            def work():
                var = getattr(app_, attr)
                var.set(bool(d.get("value")))
                if key == "auto_window_size":
                    app_._on_auto_window_size_toggle()
                else:
                    if key == "launch_on_game_start":
                        app_._ensure_tray_watcher_running()
                    app_.save_settings()
                return bool(var.get())

            try:
                value = bridge.run_on_main(work)
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 503
            return jsonify({"ok": True, "key": key, "value": value})

        @flask_app.get("/api/identity")
        def api_identity():
            try:
                import firebase_identity as fi
                return jsonify({"registered": fi.is_registered(),
                                "connected": fi.is_connected(),
                                "nickname": fi.get_nickname() or ""})
            except Exception as e:
                return jsonify({"error": str(e)}), 503

        @flask_app.get("/api/identity/nick_available")
        def api_nick_available():
            nick = (request.args.get("nick") or "").strip()
            if len(nick) < 2:
                return jsonify({"ok": False, "error": "too_short"}), 400
            try:
                import firebase_identity as fi
                avail = bool(fi.check_nickname_available(nick))
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 503
            return jsonify({"ok": True, "available": avail})

        def _identity_change(fi, nick, pin, new_pin):
            # дзеркало ui_manager._show_edit_dialog.do_save
            app_ = bridge.app
            if not pin:
                return False, "Current PIN is required"
            if new_pin and (len(new_pin) != 4 or not new_pin.isdigit()):
                return False, "New PIN must be 4 digits"
            try:
                if not fi.verify_pin(pin):
                    return False, app_.t('ui', 'wrong_pin')
            except Exception:
                return False, app_.t('ui', 'wrong_pin')
            if nick and nick != fi.get_nickname():
                if not fi.check_nickname_available(nick):
                    return False, "Nickname is taken"
                ok, msg = fi.change_nickname(nick, pin)
                if not ok:
                    return False, msg
            if new_pin:
                fi.change_pin(pin, new_pin)
            return True, ""

        @flask_app.post("/api/identity")
        def api_identity_action():
            d = request.get_json(silent=True) or {}
            action = str(d.get("action") or "")
            nick = str(d.get("nick") or "").strip()
            pin = str(d.get("pin") or "").strip()
            try:
                import firebase_identity as fi
                if action == "connect":
                    ok, msg = fi.connect()
                elif action == "disconnect":
                    fi.disconnect()
                    ok, msg = True, ""
                elif action == "register":
                    ok, msg = fi.register(nick, pin)
                elif action == "login":
                    ok, msg = fi.login(nick, pin)
                elif action == "clear_register":
                    # дзеркало Tk clear_and_register: видалити identity.json
                    try:
                        os.remove(os.path.join(config.USER_DATA_DIR,
                                               "identity.json"))
                    except Exception:
                        pass
                    ok, msg = True, ""
                elif action == "change":
                    ok, msg = _identity_change(
                        fi, nick, pin,
                        str(d.get("new_pin") or "").strip())
                else:
                    return jsonify({"ok": False, "error": "bad_action"}), 400
                state = {"registered": fi.is_registered(),
                         "connected": fi.is_connected(),
                         "nickname": fi.get_nickname() or ""}
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 503
            return jsonify({"ok": bool(ok), "msg": msg or "", **state})

        @flask_app.get("/api/help")
        def api_help():
            try:
                import help_system
                return jsonify(bridge.run_on_main(
                    lambda: help_system.web_help_data(bridge.app)))
            except Exception as e:
                return jsonify({"error": str(e)}), 503

        @flask_app.post("/api/groups/sync_apply")
        def api_groups_sync_apply():
            d = request.get_json(silent=True) or {}
            pending = []
            for item in (d.get("pending") or []):
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    pending.append((str(item[0]), str(item[1]),
                                    str(item[2] if len(item) > 2 else "")))
            box = {}

            def work():
                box["updated"] = bridge.app._apply_group_sync(pending)
                return True

            try:
                bridge.run_on_main(work)
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 503
            return jsonify({"ok": True, "updated": box.get("updated", 0)})

        @flask_app.post("/api/groups/sync_deleted")
        def api_groups_sync_deleted():
            d = request.get_json(silent=True) or {}
            action = str(d.get("action") or "")
            if action not in ("keep", "remove"):
                return jsonify({"ok": False, "error": "bad_action"}), 400
            ids = [str(x) for x in (d.get("ids") or [])]
            box = {}

            def work():
                kept, removed = bridge.app._apply_group_deleted(
                    ids, action == "keep")
                box["kept"] = kept
                box["removed"] = removed
                return True

            try:
                bridge.run_on_main(work)
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 503
            return jsonify({"ok": True, **box})

        @flask_app.post("/api/web/shell_hwnd")
        def api_web_shell_hwnd():
            global _SHELL_HWND
            d = request.get_json(silent=True) or {}
            try:
                hwnd = int(d.get("hwnd") or 0)
            except Exception:
                hwnd = 0
            if hwnd > 0:
                _SHELL_HWND = hwnd
                if bridge.auto_shell:
                    def on_ready():
                        try:
                            bridge.app._web_shell_ready()
                        except Exception:
                            pass
                        return True

                    try:
                        bridge.run_on_main(on_ready)
                    except Exception:
                        pass
            return jsonify({"ok": True})

        @flask_app.post("/api/app/quit")
        def api_app_quit():
            def work():
                # дати HTTP-відповіді дійти до сторінки перед зупинкою мосту
                bridge.app.root.after(120, bridge.app.quit_app)
                return True

            try:
                bridge.run_on_main(work)
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 503
            return jsonify({"ok": True})

        @flask_app.post("/api/web/minimize")
        def api_web_minimize():
            hwnd = _find_shell_hwnd()
            if not hwnd:
                return jsonify({"ok": False, "error": "no_shell"}), 404
            try:
                ctypes.windll.user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 503
            return jsonify({"ok": True})

        @flask_app.post("/api/web/close")
        def api_web_close():
            hwnd = _find_shell_hwnd()
            if not hwnd:
                return jsonify({"ok": False, "error": "no_shell"}), 404
            try:
                ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)
            except Exception as e:
                return jsonify({"ok": False, "error": str(e)}), 503
            return jsonify({"ok": True})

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

        # ---- Етап 4b: pointer/key/palette → painter.py --------------------
        @flask_app.post("/api/paint/event")
        def api_paint_event():
            d = request.get_json(silent=True) or {}
            t = str(d.get("t", ""))
            try:
                x, y = int(d.get("x", 0)), int(d.get("y", 0))
            except (TypeError, ValueError):
                return jsonify({"error": "bad coords"}), 400
            state = (0x0004 if d.get("ctrl") else 0) | (0x0001 if d.get("shift") else 0)
            seq = d.get("seq")
            with bridge._paint_lock:
                if isinstance(seq, int) and t != "rclick":
                    if seq <= bridge._last_seq:
                        # дублікат/retry — віддаємо останній стан без повтору
                        # (зі свіжим last_seq, щоб клієнт підняв свій seq)
                        dup = dict(bridge._last_payload or {})
                        dup["last_seq"] = int(bridge._last_seq)
                        return jsonify(dup)
                    bridge._last_seq = seq
                if t not in ("press", "drag", "release", "rclick", "ep_up"):
                    return jsonify({"error": "bad t"}), 400

                def work():
                    p = bridge.app.painter
                    # B-1: web CSS px → Tk canvas px (листбокс різний);
                    # _FakeEvent зберігає int (як і Tk event.x/y)
                    xt, yt = bridge._web_to_tk(x, y)
                    ev = _FakeEvent(x=int(round(xt)), y=int(round(yt)),
                                    state=state)
                    if t in ("press", "drag"):
                        # B1 (03.12.2026): preview компонується зі стану
                        # painter — зберігаємо останню drag-точку в Tk px
                        bridge._last_drag_tk = (ev.x, ev.y)
                    extra = None
                    if t == "ep_up":
                        # Phase 3 (03.12.2026): перетягнуто ОДНУ точку
                        # виділеного елемента (локальний прев'ю вже в браузері)
                        ok = bridge._apply_endpoint(
                            str(d.get("which", "")), xt, yt)
                        if not ok:
                            raise ValueError("ep_up: no editable selection")
                        return None, bridge._paint_payload()
                    if t == "press":
                        p.on_press(ev)
                    elif t == "drag":
                        # Web move-drag (04.12.2026): повний redraw прихованого
                        # Tk-канваса на кожен drag коштував десятки мс — під
                        # час серії drag'ів пропускаємо (фінальний — release).
                        skip = bool(getattr(p, "move_drag_active", False))
                        if skip:
                            p._web_skip_redraw = True
                        try:
                            p.on_drag(ev)
                        finally:
                            if skip:
                                p._web_skip_redraw = False
                    elif t == "release":
                        p.on_release(ev)
                    else:  # rclick — hit-test ТІЛЬКИ (модалку малює HTML)
                        idx, kind = p._find_object_index_at(xt, yt)
                        extra = {"idx": int(idx), "kind": kind}
                    if t == "drag":
                        # Рух елемента (04.12.2026): slim-дельта — лише
                        # переміщені coords + sel (повний payload 24 КБ
                        # давав p50 76 мс і елемент відставав від курсора).
                        if getattr(p, "move_drag_active", False):
                            return extra, bridge._paint_moved_delta()
                        # A3: slim — елементи/palette під малюванням не змінюються
                        return extra, {
                            "preview": bridge._paint_preview(),
                            "last_seq": int(bridge._last_seq),
                            "map_id": getattr(
                                bridge.app, "current_map_eng", None),
                            "mode": bridge.app.selected_battle_mode.get(),
                        }
                    return extra, bridge._paint_payload()

                try:
                    extra, payload = bridge.run_on_main(work)
                except Exception as e:
                    return jsonify({"error": str(e)}), 503
            bridge._last_payload = payload
            if extra is not None:
                payload = dict(payload)
                payload.update(extra)
            # A2: без _broadcast_paint — HTTP-відповідь уже несе payload;
            # подвійний applyPaint (HTTP+SSE) дав 2× rebuild на кожну подію.
            # Server-initiated (undo/select-all/бойовий синк) лишається в _emit_paint.
            return jsonify(payload)

        @flask_app.post("/api/paint/key")
        def api_paint_key():
            d = request.get_json(silent=True) or {}
            code = str(d.get("code", ""))
            ctrl = bool(d.get("ctrl"))
            phase = str(d.get("phase", "down"))
            with bridge._paint_lock:
                def work():
                    p = bridge.app.painter
                    # state: 0x0004=Ctrl; 0x0008 — такий саме біт приходить
                    # від Tk на звичайний V (див. _on_tool_hotkey:458).
                    if code in ("AltLeft", "AltRight"):
                        if phase == "down":
                            p._on_alt_press(_FakeEvent())
                        else:
                            p._on_alt_release(_FakeEvent())
                    elif code == "KeyV":
                        if ctrl:
                            p._on_clipboard_key(_FakeEvent(state=0x000C, keycode=86))
                        else:
                            p._on_tool_hotkey(_FakeEvent(state=0x0008, keycode=86))
                    elif code == "KeyC" and ctrl:
                        p._on_clipboard_key(_FakeEvent(state=0x000C, keycode=67))
                    elif code == "Delete":
                        p._on_delete_key(_FakeEvent())
                    elif code == "Escape":
                        p.on_escape_deselect(_FakeEvent())
                    elif code == "KeyA" and ctrl:
                        # Ctrl+A: web-шлях (19.12.2026 — глобальний suppress
                        # прибрано; JS шле сюди поза текстовими полями)
                        bridge.app._toggle_select_all()
                    elif code == "KeyZ" and ctrl:
                        p.ctrl_z_undo()
                    else:
                        raise ValueError(f"bad key {code}")
                    return bridge._paint_payload()

                try:
                    payload = bridge.run_on_main(work)
                except Exception as e:
                    return jsonify({"error": str(e)}), 503
            bridge._last_payload = payload
            # A2: без _broadcast_paint (див. api_paint_event)
            return jsonify(payload)

        @flask_app.post("/api/paint/palette")
        def api_paint_palette():
            d = request.get_json(silent=True) or {}
            action = str(d.get("action", ""))
            value = d.get("value")
            # POI-код "x3a" → 0x3A (int, як код у Tk-тулбарі) — ТІЛЬКИ наза́микання:
            # присвоєння value всередині work() зробило б його локальним
            # для всього замикання (UnboundLocalError на інших гілках).
            tool_code = value
            if action == "tool" and isinstance(tool_code, str) \
                    and len(tool_code) == 3 and tool_code[0] == "x":
                try:
                    tool_code = int(tool_code[1:], 16)
                except ValueError:
                    return jsonify({"error": "bad poi code"}), 400
            with bridge._paint_lock:
                def work():
                    app_ = bridge.app
                    p = app_.painter
                    pal = getattr(app_, "drawing_palette", None)
                    if pal is None:
                        # web-режим завжди має палітру (install вище)
                        raise RuntimeError("drawing_palette missing")
                    extra = None
                    if action == "tool":
                        pal._on_toolbar_click(tool_code)
                    elif action == "color":
                        pal._set_color(str(value))
                    elif action == "thickness":
                        pal._thickness_var.set(int(value or 0))
                    elif action == "size":
                        pal._size_var.set(float(value or 0))
                    elif action == "text":
                        pal.text_var.set(str(value))
                    elif action == "class":
                        # class_vars — command=, не trace → _on_any_change вручну
                        pal.class_vars[str(value)].set(bool(d.get("checked", True)))
                        pal._on_any_change()
                    elif action == "arrow":
                        var = (pal._arrow_start_var if d.get("field") == "start"
                               else pal._arrow_end_var)
                        var.set(bool(d.get("checked", True)))
                        pal._on_any_change()
                    elif action == "select_all":
                        pal._on_select_all_toggle()
                    elif action == "undo":
                        p.ctrl_z_undo()  # emit-обгортка з _install_web_mode
                    elif action == "delete":
                        pal._delete_selected()
                    elif action == "clear":
                        p._do_clear(True)  # підтвердження вже зробив HTML
                    elif action == "edit_at":
                        # value=0 (перший елемент) — НЕ через `or -1`:
                        # 0 or -1 → -1, idx 0 був недосяжний (баг 30.11.2026)
                        try:
                            idx = int(value)
                        except (TypeError, ValueError):
                            idx = -1
                        p._edit_object_at(idx)
                    elif action == "delete_at":
                        try:
                            idx = int(value)
                        except (TypeError, ValueError):
                            idx = -1
                        p._delete_object_at(idx)
                    elif action == "deselect":
                        pal.exit_edit_mode()
                    elif action == "set_map":
                        # той самий шлях що Tk-комбобокс: map_var → on_map_select
                        app_.map_var.set(str(d.get("label", "")))
                        app_.on_map_select()
                    elif action == "battle_mode":
                        app_.selected_battle_mode.set(str(value))
                        app_._on_battle_mode_changed()
                    elif action == "scheme_defaults":
                        extra = bridge._scheme_defaults(app_)
                    elif action == "scheme_save":
                        extra = bridge._scheme_save_web(
                            app_, pal, d.get("value") or {})
                    elif action == "scheme_new":
                        extra = bridge._scheme_new_web(
                            app_, pal, d.get("value") or {})
                    elif action == "scheme_load":
                        extra = bridge._scheme_load_web(
                            app_, pal, d.get("value") or {})
                    elif action == "linked_hide":
                        extra = bridge._linked_hide_web(
                            app_, pal, d.get("value") or {})
                    else:
                        raise ValueError(f"bad action {action}")
                    payload = bridge._paint_payload()
                    if extra:
                        payload.update(extra)
                    return payload

                try:
                    payload = bridge.run_on_main(work)
                except Exception as e:
                    return jsonify({"error": str(e)}), 503
            bridge._last_payload = payload
            # A2: без _broadcast_paint (див. api_paint_event)
            return jsonify(payload)

        @flask_app.post("/api/paint/resize")
        def api_paint_resize():
            d = request.get_json(silent=True) or {}
            try:
                w, h = int(d.get("w", 0)), int(d.get("h", 0))
            except (TypeError, ValueError):
                return jsonify({"error": "bad size"}), 400
            if not (10 <= w <= 10000 and 10 <= h <= 10000):
                return jsonify({"error": "bad size"}), 400
            with bridge._paint_lock:
                def work():
                    c = bridge.app.painter.canvas
                    if isinstance(c, _WebCanvasProxy):
                        c.set_size(w, h)
                    return bridge._paint_payload()

                try:
                    payload = bridge.run_on_main(work)
                except Exception as e:
                    return jsonify({"error": str(e)}), 503
            return jsonify(payload)

        @flask_app.get("/api/paint/state")
        def api_paint_state():
            with bridge._paint_lock:
                try:
                    payload = bridge.run_on_main(bridge._paint_payload)
                except Exception as e:
                    return jsonify({"error": str(e)}), 503
            return jsonify(payload)

        # POST /api/web/closed --------------------------------------------
        # 3A: web-shell (shells.py) закрився → повертаємо Tk-вікно.
        @flask_app.post("/api/web/closed")
        def api_web_closed():
            if bridge.auto_shell:
                # Етап 8: вікно закрите користувачем -> програма в трей
                def to_tray():
                    try:
                        bridge.app._web_on_shell_closed()
                    except Exception as e:
                        print(f"[WEB] shell close -> tray failed: {e}")
                    return True

                try:
                    bridge.run_on_main(to_tray)
                except Exception as e:
                    return jsonify({"error": str(e)}), 503
                return jsonify({"ok": True})

            def work():
                app = bridge.app
                app._hidden_by_web = False
                try:
                    app.root.deiconify()
                    app.root.lift()
                    app.root.focus_force()
                except Exception as e:
                    print(f"[WEB] restore Tk failed: {e}")
                # оверлей — тільки якщо дозволено (не f10/battle)
                try:
                    if (app.active_view == "maps"
                            and not app._hidden_by_f10
                            and not app._hidden_by_battle
                            and hasattr(app, "_po_win")
                            and app._po_win.winfo_exists()):
                        app._po_win.deiconify()
                        app._sync_po_pos()
                        app._po_place_top()
                except Exception:
                    pass
                print("[WEB] Tk restored (web shell closed)")
                return True

            try:
                bridge.run_on_main(work)
            except Exception as e:
                return jsonify({"error": str(e)}), 503
            return jsonify({"ok": True})

        # /api/icons/<path> ------------------------------------------------
        # Два дозволені корені (Stage 6): extracted_icons/** (loadout/tth/flags)
        # та extrated_icons/** (іконки танків по tag). Обидва — traversal-guard.
        @flask_app.get("/api/icons/<path:rel>")
        def api_icons(rel):
            if rel.startswith("extrated_icons/"):
                base = os.path.realpath(os.path.join(config.BASE_DIR, "extrated_icons"))
                sub = rel[len("extrated_icons/"):]
            else:
                base = os.path.realpath(os.path.join(config.BASE_DIR, "extracted_icons"))
                sub = rel
            path = os.path.realpath(os.path.join(base, sub))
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
                        "pid": os.getpid(),
                        "ts": round(time.time(), 3),
                    }, ensure_ascii=False)
                    yield "event: hello\ndata: " + hello + "\n\n"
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
