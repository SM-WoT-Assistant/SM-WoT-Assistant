"""
firebase_drawings.py — публікація / завантаження малюнків через RTDB REST API.
Прибрано Firestore (не працює з API key). Використовує RTDB як решта системи.
Пише в schemes/{drawing_id} — той самий шлях, що читає schemes.html.
"""
import json
import uuid
import time
import threading
import config
import requests
import firebase_identity
import firebase_reporter


def publish_drawing(map_name, map_id, elements_data, title="", comment="", comment_en="", on_done=None):
    """Публікує малюнок у RTDB (schemes/)."""
    if not firebase_reporter._is_configured():
        if on_done:
            on_done(False, "Firebase не налаштовано.")
        return

    identity = firebase_identity.get_identity()
    if not identity:
        if on_done:
            on_done(False, "Не зареєстровано. Зареєструйтесь у програмі.")
        return

    nick = identity.get("nickname", "")
    user_id = identity.get("user_id", "")
    pin_hash = identity.get("pin_hash", "")
    drawing_id = str(uuid.uuid4())

    if isinstance(elements_data, list):
        elements_str = json.dumps(elements_data, ensure_ascii=False)
        element_count = len(elements_data)
    elif isinstance(elements_data, dict):
        elements_str = json.dumps(elements_data, ensure_ascii=False)
        element_count = sum(len(v) for v in elements_data.values() if isinstance(v, list))
    elif isinstance(elements_data, str):
        elements_str = elements_data
        try:
            element_count = len(json.loads(elements_str))
        except Exception:
            element_count = 0
    else:
        elements_str = "[]"
        element_count = 0

    battle_mode = "Standard"
    if isinstance(elements_data, list):
        for el in elements_data:
            if isinstance(el, dict):
                m = el.get("modes", [])
                if m:
                    battle_mode = m[0]
                    break

    scheme = {
        "drawing_id": drawing_id,
        "map_id": map_id,
        "map_name": map_name,
        "author_nickname": nick,
        "author_id": user_id,
        "pin_hash": pin_hash,
        "title": title[:60] if title else "",
        "comment": comment[:500] if comment else "",
        "comment_en": comment_en[:500] if comment_en else "",
        "battle_mode": battle_mode,
        "elements": elements_str,
        "element_count": element_count,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }

    def _send():
        try:
            url = firebase_reporter._rtdb_url(f"schemes/{drawing_id}")
            r = requests.put(url, json=scheme, headers=config.HEADERS, timeout=10)
            ok = 200 <= r.status_code < 300
            msg = "Опубліковано!" if ok else f"Помилка: {r.status_code}"
            if on_done:
                on_done(ok, msg)
        except Exception as e:
            if on_done:
                on_done(False, str(e))

    t = threading.Thread(target=_send, daemon=True)
    t.start()


def fetch_drawings(map_name=None, limit=50, on_done=None):
    """Завантажує малюнки з RTDB schemes/."""
    if not firebase_reporter._is_configured():
        if on_done:
            on_done([])
        return

    def _fetch():
        try:
            url = firebase_reporter._rtdb_url("schemes")
            r = requests.get(url, headers=config.HEADERS, timeout=10)
            if r.status_code != 200:
                if on_done:
                    on_done([])
                return

            data = r.json()
            if not data or not isinstance(data, dict):
                if on_done:
                    on_done([])
                return

            results = []
            for key, item in data.items():
                if not item or not isinstance(item, dict):
                    continue
                if not item.get("drawing_id"):
                    continue
                if map_name and item.get("map_name") != map_name and item.get("map_id") != map_name:
                    continue

                try:
                    if isinstance(item.get("elements"), str):
                        item["elements"] = json.loads(item["elements"])
                except Exception:
                    item["elements"] = []

                results.append(item)
                if len(results) >= limit:
                    break

            results.sort(key=lambda x: x.get("created_at", ""), reverse=True)

            if on_done:
                on_done(results)
        except Exception:
            if on_done:
                on_done([])

    t = threading.Thread(target=_fetch, daemon=True)
    t.start()


def download_drawing(drawing_id, on_done=None):
    """Завантажує один малюнок з RTDB по ID."""
    if not firebase_reporter._is_configured():
        if on_done:
            on_done(None)
        return

    def _fetch():
        try:
            url = firebase_reporter._rtdb_url(f"schemes/{drawing_id}")
            r = requests.get(url, headers=config.HEADERS, timeout=10)
            if r.status_code != 200:
                if on_done:
                    on_done(None)
                return
            item = r.json()
            if not item or not isinstance(item, dict):
                if on_done:
                    on_done(None)
                return
            try:
                if isinstance(item.get("elements"), str):
                    item["elements"] = json.loads(item["elements"])
            except Exception:
                item["elements"] = []
            if on_done:
                on_done(item)
        except Exception:
            if on_done:
                on_done(None)

    t = threading.Thread(target=_fetch, daemon=True)
    t.start()


def get_all_schemes():
    """GET schemes.json -> dict {scheme_id: {map_id, author_nickname, elements, ...}}.
    Synchronous — returns dict on success, empty dict on failure."""
    if not firebase_reporter._is_configured():
        return {}
    try:
        url = firebase_reporter._rtdb_url("schemes")
        r = requests.get(url, headers=config.HEADERS, timeout=15)
        if r.status_code == 200:
            data = r.json()
            if not data or not isinstance(data, dict):
                return {}
            result = {}
            for key, item in data.items():
                if not item or not isinstance(item, dict):
                    continue
                if not item.get("elements"):
                    continue
                try:
                    if isinstance(item.get("elements"), str):
                        item["elements"] = json.loads(item["elements"])
                except Exception:
                    continue
                if isinstance(item["elements"], (list, dict)):
                    result[key] = item
            return result
    except Exception:
        pass
    return {}


def publish_base_scheme(drawing_id, scheme, on_done=None):
    """Admin: PUT base_schemes/{drawing_id} (ID token write)."""
    import admin_auth
    if not admin_auth.has_credentials():
        if on_done:
            on_done(False, "admin_creds.json missing")
        return
    try:
        # _rtdb_url_with_token очікує ПОВНИЙ URL (memory #2004); відносний
        # шлях давав requests "Invalid URL 'base_schemes/...'" (фікс 04.12.2026).
        url = admin_auth._rtdb_url_with_token(
            firebase_reporter._rtdb_url(f"base_schemes/{drawing_id}"))
        if not url:
            if on_done:
                on_done(False, "no admin token")
            return
        r = requests.put(url, json=scheme, headers=config.HEADERS, timeout=10)
        ok = 200 <= r.status_code < 300
        if on_done:
            on_done(ok, "ok" if ok else f"HTTP {r.status_code}")
    except Exception as e:
        if on_done:
            on_done(False, str(e))


def delete_base_scheme(drawing_id, on_done=None):
    """Admin: PUT null → base_schemes/{drawing_id}."""
    import admin_auth
    if not admin_auth.has_credentials():
        if on_done:
            on_done(False, "admin_creds.json missing")
        return
    try:
        url = admin_auth._rtdb_url_with_token(
            firebase_reporter._rtdb_url(f"base_schemes/{drawing_id}"))
        if not url:
            if on_done:
                on_done(False, "no admin token")
            return
        r = requests.put(url, data=b"null",
                         headers={"Content-Type": "application/json"}, timeout=10)
        ok = 200 <= r.status_code < 300
        if on_done:
            on_done(ok, "ok" if ok else f"HTTP {r.status_code}")
    except Exception as e:
        if on_done:
            on_done(False, str(e))


def fetch_base_schemes_sync():
    """GET all base_schemes from RTDB. Returns dict {drawing_id: scheme} or {}."""
    if not firebase_reporter._is_configured():
        return {}
    try:
        url = firebase_reporter._rtdb_url("base_schemes")
        r = requests.get(url, headers=config.HEADERS, timeout=15)
        if r.status_code != 200:
            return {}
        data = r.json()
        if not data or not isinstance(data, dict):
            return {}
        result = {}
        for key, item in data.items():
            if not item or not isinstance(item, dict):
                continue
            try:
                if isinstance(item.get("elements"), str):
                    item["elements"] = json.loads(item["elements"])
            except Exception:
                continue
            item.setdefault("drawing_id", key)
            item["is_base"] = True
            result[key] = item
        return result
    except Exception:
        return {}
