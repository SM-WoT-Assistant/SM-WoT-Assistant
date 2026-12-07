import tkinter as tk
from tkinter import ttk
import os
import threading
import dialog_utils
import firebase_identity
import firebase_drawings
import firebase_groups

FONT_AWE = "FontAwesome"

def build_community_items(public_schemes, groups_schemes, group_names=None):
    """Merge public + user-group schemes into download-dialog items.

    Same field set as the Tk download dialog (widget-free, used by the web
    bridge too). group_names maps group id -> display name.
    """
    group_names = group_names or {}
    merged = {}
    for sid, sdata in (public_schemes or {}).items():
        d = dict(sdata)
        d["_source"] = "public"
        merged[sid] = d
    for gid, gschemes in (groups_schemes or {}).items():
        for sid, sdata in (gschemes or {}).items():
            d = dict(sdata)
            d["_source"] = gid
            merged[f"{gid}__{sid}"] = d

    items = []
    for sid, data in merged.items():
        map_id = data.get("map_id", "")
        source = data.get("_source", "public")
        items.append({
            "scheme_id": sid,
            "map_id": map_id,
            "map_name": data.get("map_name", ""),
            "author": data.get("author_nickname", ""),
            "created": (data.get("created_at") or "")[:10],
            "comment": (data.get("comment_en") or data.get("comment") or "")[:40],
            "el_count": data.get("element_count", 0),
            "elements": data.get("elements", []),
            "source": source,
            "source_name": group_names.get(source, source),
            "author_user_id": data.get("author_id", ""),
        })
    items.sort(key=lambda x: x.get("created", ""), reverse=True)
    return items


# ==========================================================================
# Публікація схем (Етап 5d): ядра, спільні для Tk-діалогів і web_bridge.
# ==========================================================================

def build_public_publish(app, painter, scope):
    """Гварди + payload публікації в загальнодоступний вузол schemes/.

    scope="map" — поточна мапа; scope="all" — усі мапи з малюнками.
    Повертає (ok, err_key, payload): err_key — ключ перекладу
    (register_first / no_map / no_drawings / no_drawings_all),
    payload — аргументи для firebase_drawings.publish_drawing.
    """
    import config
    import firebase_identity
    if not firebase_identity.is_registered():
        return False, "register_first", None
    if scope == "map":
        map_id = getattr(app, "current_map_eng", None)
        if not map_id:
            return False, "no_map", None
        elements = painter.drawings.get(map_id) or []
        if not elements:
            return False, "no_drawings", None
        map_name = config.MAP_NAMES_EN.get(map_id, map_id)
        return True, None, {
            "map_name": map_name, "map_id": map_id,
            "elements_data": list(elements), "title": map_name,
        }
    maps_with = {k: v for k, v in painter.drawings.items()
                 if isinstance(v, list) and len(v) > 0}
    if not maps_with:
        return False, "no_drawings_all", None
    bundle = {
        "type": "all_maps",
        "drawings": dict(maps_with),
        "map_names": {k: config.MAP_NAMES_EN.get(k, k) for k in maps_with},
        "version": config.load_version(),
        "total_maps": len(maps_with),
        "total_elements": sum(len(v) for v in maps_with.values()),
    }
    return True, None, {
        "map_name": "All Maps", "map_id": "all_maps",
        "elements_data": bundle, "title": "All Maps",
    }


def publish_public_scope(app, painter, scope, desc_en, wait=False,
                         on_done=None):
    """Публікує в загальнодоступний schemes/ (спільне ядро Tk і web).

    wait=True (web) — блокує викликавача до завершення відправки
    (максимум 30 с) і повертає (ok, msg). wait=False (Tk) — стартує
    асинхронну відправку, результат приходить у on_done(ok, msg),
    повертає (True, None).
    """
    ok, err, payload = build_public_publish(app, painter, scope)
    if not ok:
        return False, err
    import firebase_drawings
    if wait:
        import threading
        done = threading.Event()
        box = {"ok": False, "msg": ""}

        def _cb(okv, msg):
            box["ok"] = bool(okv)
            box["msg"] = msg or ""
            done.set()

        firebase_drawings.publish_drawing(
            comment=desc_en, comment_en=desc_en, on_done=_cb, **payload)
        if not done.wait(timeout=30):
            return False, "timeout"
        return box["ok"], box["msg"]
    firebase_drawings.publish_drawing(
        comment=desc_en, comment_en=desc_en, on_done=on_done, **payload)
    return True, None


def publish_group_scope(app, painter, scope, desc, desc_en):
    """Публікує поточну мапу (scope="map") або всі мапи (scope="all") в
    активну закриту групу (upsert: наявна схема мапи оновлюється).

    Синхронно (як у Tk); викликавати з головного потоку. Повертає
    {ok, error(key|msg), published, errors, total, group_name,
     mode: created|updated|mixed}.
    """
    import time
    import config
    import firebase_identity
    import firebase_groups
    if not firebase_identity.is_registered():
        return {"ok": False, "error": "register_first", "published": 0,
                "errors": 0, "total": 0}
    active_group = getattr(app, "active_group_id", None)
    if not active_group or active_group == firebase_groups.PUBLIC_GROUP_ID:
        return {"ok": False, "error": "no_group", "published": 0,
                "errors": 0, "total": 0}
    groups = getattr(app, "_cached_groups", {}) or {}
    ginfo = groups.get(active_group, {})
    if not isinstance(ginfo, dict):
        ginfo = {}
    group_name = ginfo.get("name", "?")
    if ginfo.get("role", "") != "officer":
        return {"ok": False, "error": "not_officer", "published": 0,
                "errors": 0, "total": 0}
    if scope == "map":
        map_id = getattr(app, "current_map_eng", None)
        if not map_id:
            return {"ok": False, "error": "no_map", "published": 0,
                    "errors": 0, "total": 0}
        elements = painter.drawings.get(map_id) or []
        if not elements:
            return {"ok": False, "error": "no_drawings", "published": 0,
                    "errors": 0, "total": 0}
        maps = {map_id: list(elements)}
    else:
        maps = {k: v for k, v in painter.drawings.items()
                if isinstance(v, list) and len(v) > 0}
        if not maps:
            return {"ok": False, "error": "no_drawings_all", "published": 0,
                    "errors": 0, "total": 0}

    try:
        existing_group_schemes = firebase_groups.get_group_schemes(
            active_group) or {}
    except Exception:
        existing_group_schemes = {}
    scheme_by_map = {}
    for sid, sdata in existing_group_schemes.items():
        if isinstance(sdata, dict):
            scheme_by_map[sdata.get("map_id")] = sid

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    ok_count = err_count = created = updated = 0
    first_err = None
    for map_id, elements in maps.items():
        map_name = config.MAP_NAMES_EN.get(map_id, map_id)
        entry = {
            "group_id": active_group, "map_id": map_id,
            "map_name": map_name, "elements": list(elements),
            "comment": desc, "comment_en": desc_en,
            "updated_at": now, "_synced_at": now,
        }
        existing_id = scheme_by_map.get(map_id)
        if existing_id:
            ok, msg = firebase_groups.update_group_scheme(
                active_group, existing_id, elements_data=elements,
                comment=desc, comment_en=desc_en)
            if ok:
                ok_count += 1
                updated += 1
                entry["drawing_id"] = existing_id
                painter._group_schemes[existing_id] = entry
            else:
                err_count += 1
                first_err = first_err or msg
        else:
            drawing_id, ok, msg = firebase_groups.publish_to_group(
                group_id=active_group, map_id=map_id, map_name=map_name,
                elements_data=elements, comment=desc, comment_en=desc_en)
            if ok:
                ok_count += 1
                created += 1
                if drawing_id:
                    entry["drawing_id"] = drawing_id
                    painter._group_schemes[drawing_id] = entry
            else:
                err_count += 1
                first_err = first_err or msg
    if ok_count > 0:
        try:
            app._save_group_schemes_to_cache()
        except Exception:
            pass
    if updated and not created:
        mode = "updated"
    elif created and not updated:
        mode = "created"
    else:
        mode = "mixed"
    return {
        "ok": err_count == 0,
        "error": None if err_count == 0 else (first_err or "publish_failed"),
        "published": ok_count, "errors": err_count, "total": len(maps),
        "group_name": group_name, "mode": mode,
    }


class DrawingPalette(tk.Toplevel):
    def __init__(self, root, painter, app):
        super().__init__(root)
        self.painter = painter
        self.app = app

        self.overrideredirect(True)
        self.configure(bg="#222")
        self.resizable(False, False)

        self._edit_obj = None
        self._drag_data = {"x": 0, "y": 0}
        self._saved_pos = None

        self.current_color = self.app.settings.get("draw_color", "#ffaa00")
        self._default_colors = [
            "#ff0000", "#ff5500", "#ffaa00", "#ffff00",
            "#aaff00", "#00ff00", "#00ffaa", "#00ffff",
            "#0088ff", "#0000ff", "#8800ff", "#ff00ff",
            "#ffffff",
        ]
        self._color_buttons = []

        # Два РІЗНІ стани (фікс 27.09.2026 — "самовільне перемикання інструментів"):
        # _active_tool_code — ЯКИЙ ІНСТРУМЕНТ реально активний (малювання/V/Alt);
        # _sel_code — індикатор ВИДІЛЕННЯ об'єкта на кнопці його типу (#2016).
        # Раніше вони ділили одну змінну: load_object підсвічував кнопку типу
        # об'єкта, а _on_toolbar_click порівнював її з code і мовчки АКТИВУВАВ
        # інструмент замість вимкнення → "самовільне перемикання".
        self._active_tool_code = None
        self._sel_code = None
        self._sel_poi = None  # оригінальний poi виділеного text-об'єкта
        # Shift-множина (12.10.2026): типи вибраних елементів для підсвітки
        # кнопок + збережений текст рядка стану (повертається при знятті).
        self._multi_types = set()
        self._multi_status_saved = None

        self.class_vars = {
            "LT": tk.BooleanVar(value=False),
            "MT": tk.BooleanVar(value=False),
            "HT": tk.BooleanVar(value=False),
            "TD": tk.BooleanVar(value=False),
            "SPG": tk.BooleanVar(value=False),
        }
        self._thickness_var = tk.IntVar(value=int(self.app.settings.get("draw_thickness", 3)))
        self._thickness_var.trace_add("write", self._on_thickness_change)
        self._size_var = tk.DoubleVar(value=float(self.app.settings.get("draw_size", 1.3)))
        self._size_var.trace_add("write", self._on_size_change)

        self.text_var = tk.StringVar(value="")
        self.text_var.trace("w", self._validate_text)
        self.text_var.trace("w", self._on_any_change)

        self._toolbar_buttons = {}
        self._build_ui()
        self._restore_position()
        self.after(0, self._refresh_linked_schemes_list)
        self.after(50, self._update_sliders_state)
        self.bind("<Escape>", self._on_escape_key)
        self.bind("<Control-KeyPress>", self._on_clipboard_key)
        # V/Del/Alt на рівні палітри (фокус у текстовому полі = гард у хендлері)
        self.bind("<KeyPress>", self._on_tool_hotkey)
        self.bind("<Delete>", self._on_delete_key)
        self.bind("<KeyPress-Alt_L>", self._on_alt_press)
        self.bind("<KeyPress-Alt_R>", self._on_alt_press)
        self.bind("<KeyRelease-Alt_L>", self._on_alt_release)
        self.bind("<KeyRelease-Alt_R>", self._on_alt_release)

    def _build_ui(self):
        bg = "#222"
        cb_style = {"bg": bg, "fg": "white", "selectcolor": "#333", "activebackground": bg, "activeforeground": "white"}

        hdr = tk.Frame(self, bg="#2a2a2a", height=26)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(hdr, text=self.app.t('ui', 'palette_title'), bg="#2a2a2a", fg="white",
                 font=("Arial", 9, "bold")).pack(side="left", padx=8)
        tk.Button(hdr, text="\u2715", bg="#2a2a2a", fg="#aaa", bd=0,
                  font=("Arial", 8), command=self._close).pack(side="right", padx=4)

        hdr.bind("<Button-1>", self._drag_start)
        hdr.bind("<B1-Motion>", self._drag_move)
        hdr.bind("<ButtonRelease-1>", self._drag_stop)
        hdr.bind("<Enter>", lambda e: hdr.config(cursor="fleur"))

        tb = tk.Frame(self, bg="#1a1a1a")
        tb.pack(fill="x", padx=4, pady=(4, 2))

        all_tools = [
            ("select", chr(0xF245), FONT_AWE),
            ("move", chr(0xF047), FONT_AWE),
            ("marker", chr(0xF01B), FONT_AWE),
            ("arrow", chr(0xF062), FONT_AWE),
            ("brush", chr(0xF040), FONT_AWE),
            (0x3A, chr(0x3A), "XVMSymbol"),
            (0x3B, chr(0x3B), "XVMSymbol"),
            (0x3F, chr(0x3F), "XVMSymbol"),
            (0x2E, chr(0x2E), "XVMSymbol"),
            (0x2D, chr(0x2D), "XVMSymbol"),
            ("tree", chr(0xF18C), FONT_AWE),
            (0x2B, chr(0x2B), "XVMSymbol"),
            (0x42, chr(0x42), "XVMSymbol"),
            (0x45, chr(0x45), "XVMSymbol"),
            (0x50, chr(0x50), "XVMSymbol"),
            (0x52, chr(0x52), "XVMSymbol"),
            (0x5C, chr(0x5C), "XVMSymbol"),
            (0x6F, chr(0x6F), "XVMSymbol"),
            (0x2C, chr(0x2C), "XVMSymbol"),
        ]

        mid = 10
        rows = [all_tools[:mid], all_tools[mid:]]

        for row_items in rows:
            r = tk.Frame(tb, bg="#1a1a1a")
            r.pack(side="top", fill="x", pady=1)
            for code, text, font_name in row_items:
                btn_frame = tk.Frame(r, bg="#1a1a1a", width=38, height=38)
                btn_frame.pack(side="left", padx=1)
                btn_frame.pack_propagate(False)
                fs = 11 if code == "arrow" else 13 if code in ("brush", "select", "move") else 16
                # select/move (навігаційні інструменти) — світліший фон,
                # щоб відрізнятись від інструментів малювання.
                is_light = code in ("select", "move")
                btn = tk.Button(btn_frame, text=text, font=(font_name, fs),
                                bg="#555" if is_light else "#333",
                                fg="#ccc" if is_light else "#aaa",
                                bd=0, command=lambda c=code: self._on_toolbar_click(c))
                btn.pack(expand=True, fill="both")
                self._toolbar_buttons[code] = btn

        self._tb_marker = self._toolbar_buttons.get("marker")

        sep = tk.Frame(self, bg="#333", height=1)
        sep.pack(fill="x", padx=6, pady=3)

        tk.Label(self, text=self.app.t('ui', 'vehicle_class'), font=("Arial", 8, "bold"),
                 bg=bg, fg="#aaa").pack(anchor="w", padx=8, pady=(2, 0))
        cf = tk.Frame(self, bg=bg)
        cf.pack(fill="x", padx=8)
        for k, v in self.class_vars.items():
            cb = tk.Checkbutton(cf, text=k, variable=v, command=self._on_any_change,
                                **cb_style, font=("Arial", 8))
            cb.pack(side="left", padx=1)

        sep3 = tk.Frame(self, bg="#333", height=1)
        sep3.pack(fill="x", padx=6, pady=2)

        self._text_frame = tk.Frame(self, bg=bg)
        tk.Label(self._text_frame, text=self.app.t('ui', 'text_label'), font=("Arial", 8, "bold"),
                 bg=bg, fg="#aaa").pack(anchor="w")
        tef = tk.Frame(self._text_frame, bg=bg)
        tef.pack(fill="x")
        self._entry = tk.Entry(tef, textvariable=self.text_var, width=28, bg="#111", fg="white",
                                insertbackground="white", bd=1, relief="solid")
        self._entry.pack(side="left", pady=2)
        self._count_lbl = tk.Label(tef, text="0/30", bg=bg, fg="gray", font=("Arial", 8))
        self._count_lbl.pack(side="left", padx=4)
        self._text_frame.pack(fill="x", padx=8)

        self._brush_frame = tk.Frame(self, bg=bg)
        self._arrow_start_var = tk.BooleanVar(value=False)
        self._arrow_end_var = tk.BooleanVar(value=False)
        tk.Label(self._brush_frame, text="Arrow:", bg=bg, fg="#aaa",
                 font=("Arial", 8, "bold")).pack(anchor="w", padx=8, pady=(2, 0))
        af = tk.Frame(self._brush_frame, bg=bg)
        af.pack(fill="x", padx=8)
        tk.Checkbutton(af, text=self.app.t('ui', 'arrow_start'), variable=self._arrow_start_var,
                       command=self._on_any_change, **cb_style, font=("Arial", 8)).pack(side="left", padx=1)
        tk.Checkbutton(af, text=self.app.t('ui', 'arrow_end'), variable=self._arrow_end_var,
                       command=self._on_any_change, **cb_style, font=("Arial", 8)).pack(side="left", padx=1)
        self._brush_frame.pack(fill="x")
        self._brush_frame.pack_forget()

        # Thickness control + Select All button
        self._thf = tk.Frame(self, bg=bg)
        self._thf_slider_frame = tk.Frame(self._thf, bg=bg)
        self._thf_slider_frame.pack(side="left")
        tk.Label(self._thf_slider_frame, text=self.app.t('ui', 'thickness_label'), font=("Arial", 8, "bold"),
                 bg=bg, fg="#aaa").pack(side="left", padx=(8, 4))
        tk.Scale(self._thf_slider_frame, from_=1, to=10, orient="horizontal", variable=self._thickness_var,
                 showvalue=True, bg=bg, fg="#cccccc", troughcolor="#333333", bd=0,
                 highlightthickness=0, sliderlength=16, width=10,
                 length=120).pack(side="left", padx=(0, 6))
        tk.Label(self._thf_slider_frame, textvariable=self._thickness_var, font=("Arial", 9, "bold"),
                 bg=bg, fg="#ffaa00", width=2).pack(side="left")
        sb = tk.Frame(self._thf, bg=bg, width=50, height=50)
        sb.pack(side="left", padx=(6, 0))
        sb.pack_propagate(False)
        self._select_all_btn = tk.Button(sb, text="ALL", bg="#444", fg="#aaa",
                                          bd=0, font=("Arial", 9, "bold"),
                                          command=self._on_select_all_toggle)
        self._select_all_btn.pack(expand=True, fill="both")
        self._thf.pack(fill="x", padx=4, pady=(2, 0))

        # Size slider
        self._szf = tk.Frame(self, bg=bg)
        self._szf_slider_frame = tk.Frame(self._szf, bg=bg)
        self._szf_slider_frame.pack(side="left")
        tk.Label(self._szf_slider_frame, text=self.app.t('ui', 'size_label'), font=("Arial", 8, "bold"),
                 bg=bg, fg="#aaa").pack(side="left", padx=(8, 4))
        tk.Scale(self._szf_slider_frame, from_=0.3, to=3.0, resolution=0.1, orient="horizontal",
                 variable=self._size_var, showvalue=True, bg=bg, fg="#cccccc",
                 troughcolor="#333333", bd=0, highlightthickness=0, sliderlength=16,
                 width=10, length=120).pack(side="left", padx=(0, 6))
        tk.Label(self._szf_slider_frame, textvariable=self._size_var, font=("Arial", 9, "bold"),
                 bg=bg, fg="#ffaa00", width=4).pack(side="left")
        self._szf.pack(fill="x", padx=4, pady=(0, 2))

        self._sep4 = tk.Frame(self, bg="#333", height=1)
        self._sep4.pack(fill="x", padx=6, pady=2)

        tk.Label(self, text=self.app.t('ui', 'color_label'), font=("Arial", 8, "bold"),
                 bg=bg, fg="#aaa").pack(anchor="w", padx=8, pady=(2, 0))
        clf = tk.Frame(self, bg=bg)
        clf.pack(fill="x", padx=8)
        for i, hex_code in enumerate(self._default_colors):
            btn = tk.Button(clf, bg=hex_code, width=2, bd=1, relief="raised",
                            command=lambda c=hex_code: self._set_color(c))
            btn.pack(side="left", padx=1, pady=3)
            self._color_buttons.append(btn)
        self._color_preview = tk.Label(clf, text=" \u25a0 ", bg=bg, fg=self.current_color, font=("Arial", 14))
        self._color_preview.pack(side="left", padx=3)

        sep5 = tk.Frame(self, bg="#333", height=1)
        sep5.pack(fill="x", padx=6, pady=2)

        action_frame = tk.Frame(self, bg=bg)
        action_frame.pack(fill="x", padx=8, pady=(2, 2))
        self._del_btn = tk.Button(action_frame, text=self.app.t('ui', 'delete_btn').upper(),
                                  bg="#555555", fg="#888888", bd=0, font=("Arial", 8),
                                  state="disabled", command=self._delete_selected)
        self._del_btn.pack(side="left", fill="x", expand=True, padx=1)
        tk.Button(action_frame, text=self.app.t('ui', 'clear').upper(), bg="#444", fg="white",
                  bd=0, font=("Arial", 8), command=self._clear_all).pack(side="left", fill="x", expand=True, padx=1)

        sep6 = tk.Frame(self, bg="#333", height=1)
        sep6.pack(fill="x", padx=6, pady=2)

        bf = tk.Frame(self, bg=bg)
        bf.pack(fill="x", padx=8, pady=(2, 6))
        tk.Button(bf, text=self.app.t('ui', 'save_btn').upper(), bg="#444", fg="white", bd=0,
                  font=("Arial", 8, "bold"), command=self._choose_save_action).pack(side="left", fill="x", expand=True, padx=1)
        tk.Button(bf, text=self.app.t('ui', 'load_btn').upper(), bg="#444", fg="white", bd=0,
                   font=("Arial", 8, "bold"), command=self._load_from_folder).pack(side="left", fill="x", expand=True, padx=1)
        tk.Button(bf, text=self.app.t('ui', 'community_btn').upper(), bg="#446688", fg="white", bd=0,
                   font=("Arial", 8, "bold"), command=self._show_download_dialog).pack(side="left", fill="x", expand=True, padx=1)

        self._choice_frame = tk.Frame(self, bg="#333")
        tk.Label(self._choice_frame, text="", font=("Arial", 8), bg="#333", fg="#ccc",
                 height=1).pack(fill="x", padx=6, pady=(4, 2))
        self._choice_frame.pack(fill="x", padx=6, pady=4)
        self._choice_frame.pack_forget()

        self._download_frame = tk.Frame(self, bg="#222")

        self._status_lbl = tk.Label(self, text="", font=("Arial", 8), bg=bg, fg="#ffaa00",
                                     height=1, anchor="w")
        self._status_lbl.pack(fill="x", padx=8, pady=(2, 2))

        self._group_mgmt_frame = tk.Frame(self, bg="#1a1a1a")
        self._group_mgmt_frame.pack(fill="x", padx=6, pady=(0, 4))
        tk.Label(self._group_mgmt_frame, text=self.app.t('ui', 'group_schemes'), bg="#1a1a1a", fg="#888",
                 font=("Arial", 8, "bold")).pack(anchor="w", padx=4, pady=(2, 0))
        mgf = tk.Frame(self._group_mgmt_frame, bg="#1a1a1a")
        mgf.pack(fill="x", padx=4, pady=2)
        tk.Button(mgf, text=self.app.t('ui', 'group_create'), bg="#446644", fg="#99cc99",
                  bd=0, font=("Arial", 8), command=self._show_create_group_dialog
                  ).pack(side="left", fill="x", expand=True, padx=1)
        tk.Button(mgf, text=self.app.t('ui', 'group_join'), bg="#334455", fg="#99ccff",
                  bd=0, font=("Arial", 8), command=self._show_join_group_dialog
                  ).pack(side="left", fill="x", expand=True, padx=1)
        tk.Button(mgf, text=self.app.t('ui', 'group_manage'), bg="#444", fg="#ccc",
                  bd=0, font=("Arial", 8), command=self._show_manage_group_dialog
                  ).pack(side="left", fill="x", expand=True, padx=1)

        # Linked schemes list (populated by _refresh_linked_schemes_list)
        sep_linked = tk.Frame(self._group_mgmt_frame, bg="#333", height=1)
        sep_linked.pack(fill="x", padx=4, pady=(0, 2))
        self._linked_schemes_frame = tk.Frame(self._group_mgmt_frame, bg="#1a1a1a")
        self._linked_schemes_frame.pack(fill="x", padx=2, pady=(0, 2))

    def _refresh_linked_schemes_list(self):
        """Перебудовує список linked-схем у _group_mgmt_frame."""
        for w in self._linked_schemes_frame.winfo_children():
            w.destroy()
        painter = self.painter
        if not hasattr(painter, '_group_schemes') or not painter._group_schemes:
            self._adapt_palette_height()
            return
        active_group = getattr(self.app, "active_group_id", None)
        hidden = painter._hidden_download_schemes
        import config
        for drawing_id, scheme in list(painter._group_schemes.items()):
            if active_group and scheme.get("group_id") != active_group:
                continue
            map_id = scheme.get("map_id", "")
            map_name = config.MAP_NAMES_EN.get(map_id, map_id)
            updated = (scheme.get("updated_at") or "")[:10]
            sid = f"{scheme.get('group_id', '')}__{drawing_id}"
            is_hidden = sid in hidden

            row = tk.Frame(self._linked_schemes_frame, bg="#1a1a1a")
            row.pack(fill="x", pady=1)

            # Checkbox (show/hide)
            hide_var = tk.BooleanVar(value=not is_hidden)
            def toggle_hide_cb(s=sid, v=hide_var):
                if v.get():
                    hidden.discard(s)
                else:
                    hidden.add(s)
                self.app._save_group_schemes_to_cache()
            tk.Checkbutton(row, variable=hide_var, command=toggle_hide_cb,
                           bg="#1a1a1a", fg="white", selectcolor="#333",
                           activebackground="#1a1a1a").pack(side="left", padx=(4, 2))

            # Info
            label_text = f"{map_name}  {updated}"
            if is_hidden:
                label_text += " " + self.app.t('ui', 'hidden_scheme_label')
            tk.Label(row, text=label_text, bg="#1a1a1a", fg="#888" if is_hidden else "#aaa",
                     font=("Arial", 7), anchor="w").pack(side="left", padx=2, fill="x", expand=True)

        self._adapt_palette_height()

    def _adapt_palette_height(self):
        """Підганяє висоту палітри під поточний вміст."""
        self.update_idletasks()
        g = self.geometry()
        import re
        m = re.match(r'^(\d+)x(\d+)(.*)', g)
        if not m:
            return
        w, rest = m.group(1), m.group(3)
        target_h = self.winfo_reqheight()
        current_h = int(m.group(2))
        if abs(target_h - current_h) > 10:
            self.geometry(f"{w}x{target_h}{rest}")
            self._saved_pos = f"{w}x{target_h}{rest}"

    def _make_dark_header(self, parent, title):
        hdr = tk.Frame(parent, bg="#2a2a2a", height=28)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(hdr, text=title, bg="#2a2a2a", fg="white",
                 font=("Arial", 9, "bold")).pack(side="left", padx=8)
        tk.Button(hdr, text="\u2715", bg="#2a2a2a", fg="#aaa", bd=0,
                  font=("Arial", 10), activebackground="#c33", activeforeground="white",
                  command=parent.destroy).pack(side="right", padx=4)
        return hdr

    def _show_create_group_dialog(self):
        if not firebase_identity.is_registered():
            dialog_utils.dark_messagebox(self.app.root, "Groups",
                                         "Please register first to create groups.")
            return
        import firebase_groups
        dlg = tk.Toplevel(self.app.root)
        dlg.configure(bg="#222")
        dlg.overrideredirect(True)
        dlg.resizable(False, False)
        dlg.transient(self.app.root)
        dlg.attributes("-topmost", True)
        dlg.lift()
        dlg.focus_force()

        hdr = self._make_dark_header(dlg, self.app.t('ui', 'group_create_header'))
        hdr.bind("<Button-1>", lambda e: None)
        dialog_utils._DragHelper(dlg, hdr)

        f = tk.Frame(dlg, bg="#222")
        f.pack(padx=24, pady=10)
        tk.Label(f, text=self.app.t('ui', 'group_create_name_label'), bg="#222", fg="#ccc", font=("Arial", 9),
                 anchor="e", width=10).grid(row=0, column=0, padx=(0, 8), pady=4, sticky="e")
        name_var = tk.StringVar()
        tk.Entry(f, textvariable=name_var, bg="#333", fg="white",
                 insertbackground="white", width=24, font=("Arial", 10)).grid(row=0, column=1, pady=4)
        tk.Label(f, text=self.app.t('ui', 'group_create_desc_label'), bg="#222", fg="#ccc", font=("Arial", 9),
                 anchor="e", width=10).grid(row=1, column=0, padx=(0, 8), pady=4, sticky="ne")
        desc_text = tk.Text(f, height=3, width=24, bg="#333", fg="white",
                            insertbackground="white", font=("Arial", 9), wrap="word")
        desc_text.grid(row=1, column=1, pady=4)

        status_var = tk.StringVar()
        tk.Label(dlg, textvariable=status_var, bg="#222", fg="#ff6666",
                 font=("Arial", 9), wraplength=300).pack(pady=(4, 0))

        bf = tk.Frame(dlg, bg="#222")
        bf.pack(pady=(10, 14))

        def do_create():
            name = name_var.get().strip()
            desc = desc_text.get("1.0", "end-1c").strip()
            if not name:
                status_var.set(self.app.t('ui', 'group_name_required'))
                return
            gid, code = firebase_groups.create_group(name, desc)
            if gid:
                dlg.destroy()
                if hasattr(self.app, 'ui_mgr'):
                    self.app.ui_mgr._refresh_group_selector()
                self._refresh_linked_schemes_list()
                dialog_utils.dark_messagebox(self.app.root,
                    self.app.t('ui', 'group_created_title'),
                    self.app.t('ui', 'group_created_msg').format(name=name, code=code))
            else:
                status_var.set(code or self.app.t('ui', 'group_create_error'))

        tk.Button(bf, text=self.app.t('ui', 'btn_create'), bg="#446644", fg="#cfc", bd=0,
                  font=("Arial", 10, "bold"), padx=16, pady=4, command=do_create).pack(side="left", padx=6)
        tk.Button(bf, text=self.app.t('ui', 'btn_cancel'), bg="#444", fg="#aaa", bd=0,
                  font=("Arial", 10), padx=16, pady=4, command=dlg.destroy).pack(side="left", padx=6)

        dialog_utils._center_on_root(dlg, self.app.root)
        dlg.grab_set()
        self.app.root.wait_window(dlg)

    def _show_join_group_dialog(self):
        if not firebase_identity.is_registered():
            dialog_utils.dark_messagebox(self.app.root,
                self.app.t('ui', 'group_placeholder_title'),
                self.app.t('ui', 'group_not_registered_msg'))
            return
        import firebase_groups
        dlg = tk.Toplevel(self.app.root)
        dlg.configure(bg="#222")
        dlg.overrideredirect(True)
        dlg.resizable(False, False)
        dlg.transient(self.app.root)
        dlg.attributes("-topmost", True)
        dlg.lift()
        dlg.focus_force()

        hdr = self._make_dark_header(dlg, self.app.t('ui', 'group_join_header'))
        dialog_utils._DragHelper(dlg, hdr)

        tk.Label(dlg, text=self.app.t('ui', 'group_join_code_label'), bg="#222", fg="#ccc",
                 font=("Arial", 9)).pack(padx=24, pady=(14, 4))

        code_var = tk.StringVar()
        code_entry = tk.Entry(dlg, textvariable=code_var, bg="#333", fg="white",
                              insertbackground="white", width=12, font=("Arial", 14, "bold"),
                              justify="center")
        code_entry.pack(padx=24, pady=6)
        code_entry.focus_set()

        status_var = tk.StringVar()
        tk.Label(dlg, textvariable=status_var, bg="#222", fg="#ff6666",
                 font=("Arial", 9), wraplength=300).pack(pady=(4, 0))

        bf = tk.Frame(dlg, bg="#222")
        bf.pack(pady=(10, 14))

        def do_join():
            code = code_var.get().strip().upper()
            if len(code) < 3:
                status_var.set("Enter a valid invite code")
                return
            gid, name = firebase_groups.join_group(code)
            if gid:
                dlg.destroy()
                if hasattr(self.app, 'ui_mgr'):
                    self.app.ui_mgr._refresh_group_selector()
                self._refresh_linked_schemes_list()
                dialog_utils.dark_messagebox(self.app.root,
                    self.app.t('ui', 'group_joined_title'),
                    self.app.t('ui', 'group_joined_msg').format(name=name))
            else:
                status_var.set(name or self.app.t('ui', 'group_invalid_code_msg'))

        tk.Button(bf, text=self.app.t('ui', 'btn_join'), bg="#446688", fg="white", bd=0,
                  font=("Arial", 10, "bold"), padx=16, pady=4, command=do_join).pack(side="left", padx=6)
        tk.Button(bf, text=self.app.t('ui', 'btn_cancel'), bg="#444", fg="#aaa", bd=0,
                  font=("Arial", 10), padx=16, pady=4, command=dlg.destroy).pack(side="left", padx=6)

        code_entry.bind("<Return>", lambda e: do_join())
        dialog_utils._center_on_root(dlg, self.app.root)
        dlg.grab_set()
        self.app.root.wait_window(dlg)

    def _show_manage_group_dialog(self):
        import firebase_groups
        if not firebase_identity.is_registered():
            return
        identity = firebase_identity.get_identity()
        if not identity:
            return
        uid = identity.get("user_id", "")

        active_id = getattr(self.app, "active_group_id", None)
        if not active_id or active_id == firebase_groups.PUBLIC_GROUP_ID:
            dialog_utils.dark_messagebox(self.app.root,
                self.app.t('ui', 'group_placeholder_title'),
                self.app.t('ui', 'group_manage_closed_msg'))
            return

        groups = getattr(self.app, "_cached_groups", {})
        ginfo = groups.get(active_id, {})
        my_role = ginfo.get("role", "") if isinstance(ginfo, dict) else ""
        if my_role != "officer":
            dialog_utils.dark_messagebox(self.app.root,
                self.app.t('ui', 'group_placeholder_title'),
                self.app.t('ui', 'group_manage_officer_msg'))
            return

        group_data = firebase_groups.get_group_info(active_id)
        if not group_data:
            dialog_utils.dark_messagebox(self.app.root,
                self.app.t('ui', 'group_placeholder_title'),
                self.app.t('ui', 'group_manage_no_info_msg'))
            return

        import copy
        members = copy.deepcopy(group_data.get("members", {}))
        invite_code = group_data.get("invite_code", "N/A")
        group_name = group_data.get("name", "?")
        group_desc = group_data.get("description", "")

        dlg = tk.Toplevel(self.app.root)
        dlg.configure(bg="#222")
        dlg.overrideredirect(True)
        dlg.resizable(False, False)
        dlg.transient(self.app.root)
        dlg.attributes("-topmost", True)
        dlg.lift()
        dlg.focus_force()

        hdr = self._make_dark_header(dlg, self.app.t('ui', 'group_manage_header').format(name=group_name))
        dialog_utils._DragHelper(dlg, hdr)

        if group_desc:
            tk.Label(dlg, text=group_desc, bg="#222", fg="#888",
                     font=("Arial", 8)).pack(pady=(2, 4))

        icf = tk.Frame(dlg, bg="#222")
        icf.pack(pady=(2, 4))
        invite_lbl = tk.Label(icf, text=f"{self.app.t('ui', 'group_invite_code_label')} {invite_code}", bg="#222", fg="#ffaa00",
                 font=("Arial", 10, "bold"), cursor="hand2")
        invite_lbl.pack(side="left", padx=(0, 8))
        def _copy_invite(event=None):
            self.app.root.clipboard_clear()
            self.app.root.clipboard_append(invite_code)
            popup = tk.Toplevel(self.app.root)
            popup.overrideredirect(True)
            popup.configure(bg="#222")
            popup.attributes("-topmost", True)
            tk.Label(popup, text=self.app.t('ui', 'copied_to_clipboard'), bg="#222", fg="#4c4",
                     font=("Arial", 9, "bold")).pack(padx=16, pady=8)
            popup.update_idletasks()
            px = invite_lbl.winfo_rootx() + invite_lbl.winfo_width()//2 - popup.winfo_reqwidth()//2
            py = invite_lbl.winfo_rooty() + invite_lbl.winfo_height()//2 - popup.winfo_reqheight()//2
            popup.geometry(f"+{px}+{py}")
            popup.lift()
            popup.grab_set()
            self.after(2000, lambda: (popup.grab_release(), popup.destroy()))
        invite_lbl.bind("<Button-1>", _copy_invite)

        tk.Label(dlg, text=self.app.t('ui', 'group_members_label'), bg="#222", fg="#ccc",
                 font=("Arial", 9, "bold")).pack(anchor="w", padx=20, pady=(8, 2))

        mf = tk.Frame(dlg, bg="#222")
        mf.pack(padx=20, fill="x")

        for muid, minfo in members.items():
            if not isinstance(minfo, dict):
                continue
            mname = minfo.get("nickname", "?")
            mrole = minfo.get("role", "member")
            is_creator = (muid == uid)
            row = tk.Frame(mf, bg="#1a1a1a")
            row.pack(fill="x", pady=1)
            tk.Label(row, text=mname, bg="#1a1a1a", fg="white",
                     font=("Arial", 9)).pack(side="left", padx=8, pady=3)
            role_lbl = self.app.t('ui', 'group_officer_label') if mrole == "officer" else ""
            if role_lbl:
                tk.Label(row, text=role_lbl, bg="#1a1a1a", fg="#ffaa00",
                         font=("Arial", 8, "bold")).pack(side="left", padx=4)

            if not is_creator:
                def on_kick(muid=muid):
                    firebase_groups.leave_group(active_id, muid)
                    row.destroy()
                tk.Button(row, text=self.app.t('ui', 'btn_remove'), bg="#553333", fg="#cc9999",
                          bd=0, font=("Arial", 7), padx=6,
                          command=on_kick).pack(side="right", padx=4, pady=2)

        # ═══ Group Schemes section ═══
        tk.Label(dlg, text=self.app.t('ui', 'group_schemes_section_label'),
                 bg="#222", fg="#ccc", font=("Arial", 9, "bold")).pack(anchor="w", padx=20, pady=(10, 2))

        sf = tk.Frame(dlg, bg="#222")
        sf.pack(padx=20, fill="x")

        group_schemes = firebase_groups.get_group_schemes(active_id)
        if group_schemes:
            for sid, sdata in sorted(group_schemes.items(),
                                     key=lambda x: x[1].get("updated_at", ""), reverse=True):
                if not isinstance(sdata, dict):
                    continue
                row = tk.Frame(sf, bg="#1a1a1a")
                row.pack(fill="x", pady=1)
                mid = sdata.get("map_id", "?")
                mname = sdata.get("map_name", "")
                comment = (sdata.get("comment") or "")[:30]
                updated = (sdata.get("updated_at") or "")[:10]
                info = f"{mname or mid}  |  {updated}"
                if comment:
                    info += f"  —  {comment}"
                tk.Label(row, text=info, bg="#1a1a1a", fg="#aaa",
                         font=("Arial", 8), anchor="w").pack(side="left", padx=8, pady=3, fill="x", expand=True)

                def on_delete_scheme(sid=sid):
                    yes = dialog_utils.dark_confirmbox(dlg,
                        self.app.t('ui', 'group_scheme_delete_confirm'),
                        f"{mname or mid}: {sdata.get('comment', '')[:40] or '?'}")
                    if yes:
                        firebase_groups.delete_group_scheme(active_id, sid)
                        firebase_groups.invalidate_group_schemes_cache(active_id)
                        row.destroy()
                        if not any(c.winfo_children() for c in (sf,)):
                            no_schemes_lbl = tk.Label(sf, text="—", bg="#222", fg="#555",
                                                       font=("Arial", 8))
                            no_schemes_lbl.pack(pady=2)

                tk.Button(row, text=self.app.t('ui', 'btn_remove'), bg="#553333", fg="#cc9999",
                          bd=0, font=("Arial", 7), padx=6,
                          command=on_delete_scheme).pack(side="right", padx=4, pady=2)
        else:
            tk.Label(sf, text="—", bg="#222", fg="#555",
                     font=("Arial", 8)).pack(pady=2)

        bf = tk.Frame(dlg, bg="#222")
        bf.pack(pady=(12, 14))

        def _delete_group():
            yes = dialog_utils.dark_confirmbox(dlg,
                self.app.t('ui', 'group_delete_confirm_title'),
                self.app.t('ui', 'group_delete_confirm_msg').format(name=group_name))
            if not yes:
                return
            firebase_groups.delete_group(active_id)
            dlg.destroy()
            if hasattr(self.app, 'ui_mgr'):
                self.app.ui_mgr._refresh_group_selector()
            self._refresh_linked_schemes_list()
            self.app._stop_group_sync()
            self.app.active_group_id = firebase_groups.PUBLIC_GROUP_ID
            self.app.ui_mgr._on_group_select()

        tk.Button(bf, text=self.app.t('ui', 'btn_delete_group'), bg="#553333", fg="#cc9999",
                  bd=0, font=("Arial", 9), padx=10, pady=3,
                  command=_delete_group).pack(side="left", padx=4)
        tk.Button(bf, text=self.app.t('ui', 'btn_close'), bg="#444", fg="#aaa",
                  bd=0, font=("Arial", 9), padx=10, pady=3,
                  command=dlg.destroy).pack(side="left", padx=4)

        dialog_utils._center_on_root(dlg, self.app.root)
        dlg.grab_set()
        self.app.root.wait_window(dlg)

    def _on_toolbar_click(self, code):
        self._lift_self()
        if self._edit_obj:
            self.exit_edit_mode()

        if self._active_tool_code == code:
            self._deactivate_tool()
            return

        self._set_tool_from_code(code)

    def _set_tool_from_code(self, code):
        self._active_tool_code = code
        self._update_toolbar_buttons()
        if code in ("arrow", "brush"):
            self.painter.set_tool(code)
        elif code == "marker":
            self.painter.set_tool("marker")
        elif code in ("select", "move"):
            self.painter.set_tool(code)
        else:
            self.painter.set_tool("text")
        self._color_preview.config(fg=self.current_color)
        self._update_color_buttons()
        if code == "brush":
            self._brush_frame.pack(fill="x", before=self._sep4)
        else:
            self._brush_frame.pack_forget()

    def _deactivate_tool(self):
        self._active_tool_code = None
        self._update_toolbar_buttons()
        self.painter.set_tool(None)
        self._brush_frame.pack_forget()

    def _highlight_toolbar_button(self, code):
        # Індикатор ВИДІЛЕННЯ об'єкта (#2016) — пише тільки в _sel_code.
        # _active_tool_code не чіпає: це стан реально активного інструмента.
        self._sel_code = code
        self._update_toolbar_buttons()

    def update_multi_selection(self):
        """Індикатор Shift-множини (варіант A, 12.10.2026): без рамок на
        canvas — підсвітка кнопок типів усіх вибраних елементів + рядок
        стану «Selected: N»."""
        p = self.painter
        codes = set()
        map_id = getattr(self.app, "current_map_eng", None)
        objects = p.drawings.get(map_id, []) if map_id else []
        for i in getattr(p, "_multi_sel", set()):
            if 0 <= i < len(objects):
                t = objects[i].get("type")
                if t:
                    codes.add(t)
        self._multi_types = codes
        if codes:
            # Вибрано декілька — одиночний індикатор не актуальний.
            self._sel_code = None
        self._update_toolbar_buttons()
        status = getattr(self.app, "status_label", None)
        if status is not None:
            if codes:
                # Запам'ятовуємо текст, щоб повернути його при знятті вибору.
                if self._multi_status_saved is None:
                    try:
                        self._multi_status_saved = (
                            status.cget("text"), status.cget("bg"))
                    except Exception:
                        self._multi_status_saved = None
                status.config(
                    text=self.app.t('ui', 'status_selected_n').format(
                        n=len(p._multi_sel)),
                    bg="#33301a")
            elif self._multi_status_saved is not None:
                try:
                    status.config(text=self._multi_status_saved[0],
                                  bg=self._multi_status_saved[1] or "#1a1a1a")
                except Exception:
                    pass
                self._multi_status_saved = None

    def _update_toolbar_buttons(self):
        active_bg = "#ffaa00"
        active_fg = "black"
        inactive_bg = "#333"
        inactive_fg = "#aaa"
        # Виділений об'єкт (не активний інструмент) — темно-помаранчевий:
        # відрізняється і від активного (#ffaa00), і від неактивного (#333).
        sel_bg = "#6b4400"
        sel_fg = "#ffcc66"
        # select/move (навігаційні) — світліший неактивний стан, як при
        # створенні кнопок (#555/#ccc), щоб відрізнятись від малювання.
        light_codes = ("select", "move")
        for code, btn in self._toolbar_buttons.items():
            is_active = (code == self._active_tool_code)
            # Множинне виділення: кожен тип, що зустрічається у виборі,
            # підсвічується темно-помаранчевим (#6b4400) — варіант A.
            is_sel = (not is_active) and (
                code == self._sel_code or code in getattr(self, "_multi_types", set()))
            light = code in light_codes
            if is_active:
                bg, fg = active_bg, active_fg
            elif is_sel:
                bg, fg = sel_bg, sel_fg
            else:
                bg = "#555" if light else inactive_bg
                fg = "#ccc" if light else inactive_fg
            btn.config(bg=bg, fg=fg)

    def _on_select_all_toggle(self):
        self.painter.toggle_select_all()
        if self.painter.select_all_active():
            self.painter.apply_thickness_to_all(self._thickness_var.get())
        self._update_select_all_btn()
        self._update_sliders_state()

    def _update_select_all_btn(self):
        active = self.painter.select_all_active()
        self._select_all_btn.config(
            bg="#ffaa00" if active else "#444",
            fg="black" if active else "#aaa",
        )

    def _has_lines_on_map(self):
        map_id = getattr(self.app, "current_map_eng", None)
        if not map_id or map_id not in self.painter.drawings:
            return False
        return any(obj.get("type") in ("marker", "arrow", "brush") for obj in self.painter.drawings[map_id])

    def _update_sliders_state(self):
        select_all = self.painter.select_all_active()
        editing = self._edit_obj is not None

        thick_enabled = select_all or (editing and self._edit_obj.get("type") in ("marker", "arrow", "brush"))
        size_enabled = select_all or editing

        state_t = "normal" if thick_enabled else "disabled"
        state_s = "normal" if size_enabled else "disabled"
        for child in self._thf_slider_frame.winfo_children():
            child.config(state=state_t) if isinstance(child, (tk.Scale, tk.Label, tk.Button)) else None
        for child in self._szf_slider_frame.winfo_children():
            child.config(state=state_s) if isinstance(child, (tk.Scale, tk.Label, tk.Button)) else None

    def _validate_text(self, *args):
        t = self.text_var.get()
        if len(t) > 30:
            self.text_var.set(t[:30])
            self._entry.config(bg="#550000")
        else:
            self._entry.config(bg="#111")
        self._count_lbl.config(text=f"{len(self.text_var.get())}/30")

    def _lift_self(self):
        try:
            po = self.app._po_win if hasattr(self.app, '_po_win') else self.app.root
            self.lift(aboveThis=po)
        except:
            pass

    def _on_thickness_change(self, *args):
        if getattr(self, '_loading_obj', False):
            return
        self.painter._thickness = self._thickness_var.get()
        if self.painter.select_all_active():
            self.painter.apply_thickness_to_all(self._thickness_var.get())
        elif self._edit_obj and self.app.current_map_eng:
            objs = self.painter.drawings.get(self.app.current_map_eng) or []
            idx = int(getattr(self.painter, "_editing_idx", -1))
            if not (0 <= idx < len(objs) and objs[idx] is self._edit_obj):
                # ghost/розсинхрон індексів (фікс 04.12.2026): не пишемо в
                # неіснуючий об'єкт і не плодимо биті undo-записи.
                self.exit_edit_mode()
            else:
                # Ctrl+Z для товщини (04.12.2026): раніше зміна не потрапляла
                # в історію → undo знімав ПОПЕРЕДНЮ дію (могла зникнути лінія).
                # Один запис на серію протягування (як у сайзу).
                cached = getattr(self, "_thick_undo_cache", None)
                top = (self.painter._undo_stack[-1]
                       if self.painter._undo_stack else None)
                if not (cached and cached[0] is top and cached[1] == idx):
                    op = ("update", self.app.current_map_eng, idx,
                          {"thickness": int(self._edit_obj.get("thickness", 3))})
                    self.painter._undo_stack.append(op)
                    self._thick_undo_cache = (op, idx)
                self._on_any_change()
        self.app.settings["draw_thickness"] = self._thickness_var.get()
        self._save_draw_prefs()

    def _on_size_change(self, *args):
        if getattr(self, '_loading_obj', False):
            return
        if self.painter.select_all_active():
            self.painter.apply_scale_to_all(self._size_var.get())
            self._auto_save_if_matches_existing()
            self._autosave_current_scheme()
        elif self._edit_obj and self.app.current_map_eng:
            # Ctrl+Z для сайзу (04.12.2026): раніше слайдер мутував scale без
            # undo-запису. Один запис на серію протягування (як у товщини);
            # індекс валідний лише за identity з _edit_obj (ghost-guard).
            objs = self.painter.drawings.get(self.app.current_map_eng) or []
            idx = int(getattr(self.painter, "_editing_idx", -1))
            if not (0 <= idx < len(objs) and objs[idx] is self._edit_obj):
                self.exit_edit_mode()
            else:
                cached = getattr(self, "_size_undo_cache", None)
                top = (self.painter._undo_stack[-1]
                       if self.painter._undo_stack else None)
                if not (cached and cached[0] is top and cached[1] == idx):
                    op = ("update", self.app.current_map_eng, idx,
                          {"scale": float(self._edit_obj.get("scale", 1.0))})
                    self.painter._undo_stack.append(op)
                    self._size_undo_cache = (op, idx)
                self._edit_obj["scale"] = self._size_var.get()
                self.painter.save_drawings()
                self.painter.redraw()
                self._auto_save_if_matches_existing()
                self._autosave_current_scheme()
        self.app.settings["draw_size"] = self._size_var.get()
        self._save_draw_prefs()

    def _save_draw_prefs(self):
        try:
            self.app.save_settings()
        except Exception:
            pass

    def _on_any_change(self, *args):
        if getattr(self, '_loading_obj', False):
            return
        self._lift_self()
        if self.painter.select_all_active():
            map_id = getattr(self.app, "current_map_eng", None)
            if map_id and map_id in self.painter.drawings:
                new_classes = [k for k, v in self.class_vars.items() if v.get()]
                for obj in self.painter.drawings[map_id]:
                    obj["classes"] = new_classes
                self.painter.redraw()
                self.painter.save_drawings()
                self._auto_save_if_matches_existing()
                self._autosave_current_scheme()
            return
        if self._edit_obj:
            self._write_to_object(self._edit_obj)
            self.painter.redraw()
            self.painter.save_drawings()
            self._auto_save_if_matches_existing()
            self._autosave_current_scheme()

    def _as_dbg(self, msg):
        """[AS] autosave diagnostics -> file (03.10.2026: no scheme save hit
        the DB since 26.09 - every silent early-return gets a fact line)."""
        try:
            import time as _t
            p = os.path.join(os.environ.get('TEMP', ''), 'opencode',
                             'autosave_dbg.txt')
            _d = os.path.dirname(p)
            if not os.path.isdir(_d):
                os.makedirs(_d)
            with open(p, 'a', encoding='utf-8') as _f:
                _f.write('[AS %s] %s\n' % (_t.strftime('%H:%M:%S'), msg))
        except Exception:
            pass

    def _autosave_current_scheme(self):
        """Auto-save current map's drawings to the active scheme (_editing_scheme)."""
        es = getattr(self.app, '_editing_scheme', None)
        if not es or not es.get('name'):
            self._as_dbg('skip: es=%s' % ('None' if not es else 'no-name'))
            return
        if es.get('is_base') and not getattr(self.app, '_admin_present', False):
            self._as_dbg('skip: base-scheme guard (name=%r)' % es.get('name'))
            return
        map_id = getattr(self.app, "current_map_eng", None)
        if not map_id:
            self._as_dbg('skip: no current_map_eng (es=%r)' % es.get('name'))
            return
        if es.get('map_id') and es.get('map_id') != map_id:
            self._as_dbg('skip: es.map=%r != canvas.map=%r' % (es.get('map_id'), map_id))
            return
        current = self.painter.drawings.get(map_id, [])
        if not current:
            self._as_dbg('skip: empty canvas (map=%r es=%r)' % (map_id, es.get('name')))
            return
        import tactics_manager
        import config
        tactics_manager.save_scheme_to_db(
            config.SCHEMES_FILE, map_id,
            config.MAP_NAMES_EN.get(map_id, map_id),
            self.app.scheme_save_mode(),
            self.painter.drawings,
            scheme_name=es.get('name', ''),
            description=es.get('desc', ''),
            source='local', section='tactic' if getattr(self.app, 'active_view', 'maps') == 'tactic' else 'maps')
        self._as_dbg('OK: %r map=%s mode=%s n=%d' % (
            es.get('name'), map_id, self.app.scheme_save_mode(), len(current)))
        self._status_lbl.config(text="Auto-saved: %s" % es.get('name'), bg="#1a3322")
        self.app._refresh_saved_schemes_list()
        if es.get('is_base') and getattr(self.app, '_admin_present', False):
            def _push():
                try:
                    import firebase_drawings
                    db = tactics_manager._load_db(config.SCHEMES_FILE)
                    for did, s in db.items():
                        if (s.get('scheme_name') == es.get('name')
                                and s.get('map_id') == map_id):
                            firebase_drawings.publish_base_scheme(did, s)
                            break
                except Exception as e:
                    print(f"[BASE] RTDB push error: {e}")
            threading.Thread(target=_push, daemon=True).start()

    def _auto_save_if_matches_existing(self):
        """Auto-save current drawing if it matches an existing saved scheme."""
        map_id = getattr(self.app, "current_map_eng", None)
        if not map_id:
            return
        current = self.painter.drawings.get(map_id, [])
        if not current:
            return
        import tactics_manager
        import config
        is_admin = getattr(self.app, '_admin_present', False)
        mode = self.app.selected_battle_mode.get()
        existing_schemes = tactics_manager.list_schemes_from_db(config.SCHEMES_FILE, mode=mode)
        current_coords = {tuple(e.get("coords", [])) for e in current}
        for s in existing_schemes:
            if s.get("map_id") != map_id:
                continue
            if s.get("is_base") and not is_admin:
                continue
            sc = {tuple(e.get("coords", [])) for e in s.get("elements", [])}
            if current_coords == sc:
                ok, _ = tactics_manager.save_scheme_to_db(
                    config.SCHEMES_FILE, map_id, s.get("map_name", map_id), mode,
                    self.painter.drawings, scheme_name=s.get("scheme_name", ""),
                    description=s.get("description", ""), source=s.get("source", "local"), section='tactic' if getattr(self.app, 'active_view', 'maps') == 'tactic' else 'maps')
                if ok:
                    self._status_lbl.config(text="Auto-saved", bg="#1a3322")
                break

    def _set_color(self, c):
        self.current_color = c
        self._color_preview.config(fg=c)
        self._update_color_buttons()
        self.app.settings["draw_color"] = c
        self.app.save_settings()
        self._on_any_change()

    def _update_color_buttons(self):
        for i, btn in enumerate(self._color_buttons):
            if i < len(self._default_colors):
                bg = self._default_colors[i]
                is_active = (bg == self.current_color)
                btn.config(bg=bg,
                           bd=2 if is_active else 1,
                           relief="sunken" if is_active else "raised")

    def _delete_selected(self):
        if self.painter.multi_sel_active():
            # Shift-множина має пріоритет над одиночним виділенням:
            # видаляється вся множина одним undo-записом.
            self.painter._delete_multi_sel()
            return
        if self.painter.select_all_active():
            self.painter._delete_all_selected()
            return
        if self._edit_obj is not None:
            self.app.painter._delete_edited_object()
            self.exit_edit_mode()

    def _clear_all(self):
        self._lift_self()
        if not self.app.current_map_eng:
            return
        self.app.ask_clear_confirm(
            self.app.translate_map_name(self.app.current_map_eng),
            self.painter._do_clear,
        )

    def _export(self):
        self._lift_self()
        self.app.export_current_tactic()

    def _export_all(self):
        self._lift_self()
        self.app.export_all_tactics()

    def _import_unified(self):
        self._lift_self()
        self.app.import_tactic_unified()

    def _load_from_folder(self):
        self._lift_self()
        import tactics_manager
        mode = self.app.selected_battle_mode.get()
        map_id = self.app.current_map_eng
        db_path = config.SCHEMES_FILE
        all_schemes = tactics_manager.list_schemes_from_db(db_path, mode=mode)
        schemes = [s for s in all_schemes if s.get('map_id') == map_id]
        if not schemes:
            dialog_utils.dark_messagebox(self.app.root, "Load", "No saved schemes found.", is_error=True)
            return
        dlg, hdr = dialog_utils.make_custom_dialog(self.app.root, "Load Scheme")
        dialog_utils._DragHelper(dlg, hdr)
        dlg.grab_set()
        bg = "#222"
        tk.Label(dlg, text=f"Saved schemes ({mode})", bg=bg, fg="#ffaa00",
                 font=("Arial", 10, "bold")).pack(padx=16, pady=(12, 8), anchor="w")
        lf = tk.Frame(dlg, bg=bg)
        lf.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        lb = tk.Listbox(lf, bg="#1a1a1a", fg="#ccc", selectbackground="#444",
                        selectforeground="white", font=("Arial", 9), activestyle="none")
        lb.pack(fill="both", expand=True)
        vsb = tk.Scrollbar(lf, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        for s in schemes:
            name = s.get('scheme_name', s.get('map_name', ''))
            label = f"{name}  ({s['saved_at'][:16]})"
            lb.insert("end", label)
        selected_scheme = [None]
        def on_ok():
            sel = lb.curselection()
            if sel:
                selected_scheme[0] = schemes[sel[0]]
            dlg.destroy()
        def on_delete():
            sel = lb.curselection()
            if sel:
                sid = schemes[sel[0]]['drawing_id']
                if dialog_utils.dark_confirmbox(dlg, "Delete", f"Delete {schemes[sel[0]]['map_name']}?"):
                    es = getattr(self.app, '_editing_scheme', None)
                    was_editing = bool(es and es.get('drawing_id') == sid)
                    tactics_manager.delete_scheme_from_db(db_path, sid)
                    if was_editing:
                        self.app._editing_scheme = None
                    if self.app.settings.get("last_selected_scheme") == schemes[sel[0]].get('scheme_name', ''):
                        self.app.settings["last_selected_scheme"] = ""
                    lb.delete(sel[0])
                    del schemes[sel[0]]
                    self.app._refresh_saved_schemes_list()
                    if getattr(self.app, 'saved_schemes_cb', None) and (self.app.saved_schemes_cb['values'] or []):
                        self.app.root.after(0, self.app._on_saved_scheme_select)
        bf = tk.Frame(dlg, bg=bg)
        bf.pack(pady=(0, 12))
        tk.Button(bf, text="Load", bg="#446644", fg="#cfc", bd=0,
                  font=("Arial", 9, "bold"), padx=12, pady=4, command=on_ok).pack(side="left", padx=4)
        tk.Button(bf, text="Delete", bg="#553333", fg="#ff6666", bd=0,
                  font=("Arial", 9), padx=12, pady=4, command=on_delete).pack(side="left", padx=4)
        tk.Button(bf, text="Cancel", bg="#444", fg="#aaa", bd=0,
                  font=("Arial", 9), padx=12, pady=4, command=dlg.destroy).pack(side="left", padx=4)
        dlg.update_idletasks()
        dialog_utils._center_on_root(dlg, self.app.root)
        dlg.geometry(f"420x350")
        self.app.root.wait_window(dlg)
        if selected_scheme[0]:
            scheme = selected_scheme[0]
            map_id = scheme.get('map_id', '')
            elements = scheme.get('elements', [])
            self.app.painter.drawings[map_id] = elements
            self.app.data_mgr.save_drawings(self.app.painter.drawings)
            if self.app.current_map_eng == map_id:
                self.app.painter.redraw()
            if scheme.get('is_base'):
                # Базова схема — два рядки, як у _on_saved_scheme_select_impl
                # (09.11.2026): статус + напис джерела (транзійний).
                self.app.status_label.config(
                    text="Loaded: %s\n%s wotmapsbyyaya.com/maps" % (
                        scheme.get('map_name', ''),
                        self.app.t('ui', 'tactic_maps_source')),
                    bg="#1a3322")
            else:
                self.app.status_label.config(text=f"Loaded: {scheme.get('map_name', '')}", bg="#1a3322")

    def _choose_publish_action(self):
        self._lift_self()
        if not firebase_identity.is_registered():
            self._show_custom_message(
                self.app.t('ui', 'publish_map'),
                self.app.t('ui', 'publish_register_first'))
            return
        import config
        active_group = getattr(self.app, 'active_group_id', firebase_groups.PUBLIC_GROUP_ID)
        groups = getattr(self.app, '_cached_groups', {})
        ginfo = groups.get(active_group, {})
        group_name = ginfo.get("name", "Public") if isinstance(ginfo, dict) else "Public"

        if active_group == firebase_groups.PUBLIC_GROUP_ID:
            map_name = config.MAP_NAMES_EN.get(self.app.current_map_eng, self.app.current_map_eng)
            def on_map():
                self._hide_choice_inline()
                self._publish()
            def on_all():
                self._hide_choice_inline()
                self._publish_all()
            self._show_choice_inline(
                self.app.t('ui', 'publish_what'),
                map_name, on_map,
                self.app.t('ui', 'publish_all'), on_all)
        else:
            my_role = ginfo.get("role", "") if isinstance(ginfo, dict) else ""
            if my_role != "officer":
                self._show_custom_message(
                    self.app.t('ui', 'publish_map'),
                    "Only officer can publish to this group.")
                return
            map_name = config.MAP_NAMES_EN.get(self.app.current_map_eng, self.app.current_map_eng)
            def on_map_group():
                self._hide_choice_inline()
                self._publish_to_group()
            def on_all_group():
                self._hide_choice_inline()
                self._publish_all_to_group()
            self._show_choice_inline(
                f"Publish to group \"{group_name}\":",
                map_name, on_map_group,
                self.app.t('ui', 'publish_all'), on_all_group)

    def _ask_scheme_name_desc(self, title_key, default_name="", exclude_id=None):
        """Стандартний діалог "назва + опис" схеми. Повертає (name, desc) або None.

        Валідація: обидва поля обов'язкові; назва унікальна по всьому БД
        (крім exclude_id — для rename поточної схеми). Опис без обмежень.
        """
        import tactics_manager
        import config
        dlg, hdr = dialog_utils.make_custom_dialog(self.app.root, self.app.t('ui', title_key))
        dialog_utils._DragHelper(dlg, hdr)
        dlg.grab_set()
        bg = "#222"

        warning_var = tk.StringVar()
        warning_lbl = tk.Label(dlg, textvariable=warning_var, bg=bg, fg="#ff4444",
                               font=("Arial", 9, "bold"))

        tk.Label(dlg, text=self.app.t('ui', 'scheme_name_label') + " *", bg=bg, fg="#ffaa00",
                 font=("Arial", 10, "bold")).pack(padx=20, pady=(14, 4), anchor="w")
        name_var = tk.StringVar(value=default_name)
        name_entry = tk.Entry(dlg, textvariable=name_var, font=("Arial", 11),
                              bg="#333", fg="white", insertbackground="white",
                              width=30, relief="flat", bd=4)
        name_entry.pack(padx=20, pady=(0, 8))
        name_entry.select_range(0, "end")
        name_entry.focus_set()

        tk.Label(dlg, text=self.app.t('ui', 'scheme_desc_label') + " *", bg=bg, fg="#aaa",
                 font=("Arial", 9)).pack(padx=20, pady=(0, 4), anchor="w")
        desc_var = tk.StringVar()
        desc_entry = tk.Entry(dlg, textvariable=desc_var, font=("Arial", 10),
                              bg="#333", fg="white", insertbackground="white",
                              width=30, relief="flat", bd=4)
        desc_entry.pack(padx=20, pady=(0, 4))

        tk.Label(dlg, text=self.app.t('ui', 'scheme_fields_hint'), bg=bg, fg="#666",
                 font=("Arial", 8)).pack(padx=20, pady=(0, 2), anchor="w")

        def clear_warning(*_):
            warning_lbl.pack_forget()
            name_entry.config(bg="#333")
            desc_entry.config(bg="#333")
        name_var.trace_add("write", clear_warning)
        desc_var.trace_add("write", clear_warning)

        result = [None]

        def on_ok():
            name = name_var.get().strip()
            desc = desc_var.get().strip()
            if not name or not desc:
                warning_var.set(self.app.t('ui', 'save_fields_required'))
                warning_lbl.pack(padx=20, pady=(0, 2), anchor="w")
                if not name:
                    name_entry.config(bg="#552222")
                if not desc:
                    desc_entry.config(bg="#552222")
                return
            # user-wide uniqueness: будь-яка мапа/режим, крім exclude_id
            try:
                db = tactics_manager._load_db(config.SCHEMES_FILE)
                for did, s in db.items():
                    if exclude_id and did == exclude_id:
                        continue
                    if (s.get("scheme_name") or "").strip() == name:
                        warning_var.set(self.app.t('ui', 'scheme_name_duplicate'))
                        warning_lbl.pack(padx=20, pady=(0, 2), anchor="w")
                        name_entry.config(bg="#552222")
                        return
            except Exception:
                pass  # БД недоступна — не блокуємо збереження
            result[0] = (name, desc)
            dlg.destroy()

        def on_cancel():
            result[0] = None
            dlg.destroy()

        name_entry.bind("<Return>", lambda e: on_ok())
        desc_entry.bind("<Return>", lambda e: on_ok())
        name_entry.bind("<Escape>", lambda e: on_cancel())
        desc_entry.bind("<Escape>", lambda e: on_cancel())
        bf = tk.Frame(dlg, bg=bg)
        bf.pack(pady=(0, 12))
        tk.Button(bf, text=self.app.t('ui', 'save_btn'), bg="#446644", fg="#cfc", bd=0,
                  font=("Arial", 9, "bold"), padx=12, pady=4, command=on_ok).pack(side="left", padx=4)
        tk.Button(bf, text=self.app.t('ui', 'cancel_btn'), bg="#444", fg="#aaa", bd=0,
                  font=("Arial", 9), padx=12, pady=4, command=on_cancel).pack(side="left", padx=4)
        dlg.update_idletasks()
        dialog_utils._center_on_root(dlg, self.app.root)
        dlg.geometry(f"420x280")
        self.app.root.wait_window(dlg)
        if not result[0]:
            return None
        return result[0]

    def _validate_scheme_name_desc(self, name, desc, exclude_id=None,
                                   force_new_name=False, orig_base_name=""):
        """Pure validation for scheme name+desc (Tk dialogs share the rules).

        Returns localized error text or None. Mirrors _ask_scheme_name_desc +
        _show_save_or_discard_dialog checks: both fields required; name unique
        user-wide except exclude_id; base schemes not overwritable by users.
        """
        import tactics_manager
        import config
        name = (name or "").strip()
        desc = (desc or "").strip()
        if not name or not desc:
            return self.app.t('ui', 'save_fields_required')
        if force_new_name and name == (orig_base_name or ""):
            return self.app.t('ui', 'base_no_overwrite')
        try:
            db = tactics_manager._load_db(config.SCHEMES_FILE)
            for did, s in db.items():
                if exclude_id and did == exclude_id:
                    continue
                if (s.get("scheme_name") or "").strip() == name:
                    if (s.get('is_base')
                            and not getattr(self.app, '_admin_present', False)):
                        return self.app.t('ui', 'base_no_overwrite')
                    return self.app.t('ui', 'scheme_name_duplicate')
        except Exception:
            pass  # БД недоступна — не блокуємо збереження
        return None

    def _save_scheme_named(self, scheme_name, description):
        """Core save: persist current canvas as a scheme (no dialog).

        Used by the Tk Save dialog (after input) and the web bridge.
        Returns (ok, text).
        """
        import tactics_manager
        import config
        map_id = self.app.current_map_eng
        if not map_id:
            return False, "No map selected"
        map_name = config.MAP_NAMES_EN.get(map_id, map_id)
        drawings = self.app.painter.drawings
        if map_id not in drawings or not drawings[map_id]:
            return False, "No drawings to save."
        mode = self.app.scheme_save_mode()
        ok, result_text = tactics_manager.save_scheme_to_db(
            config.SCHEMES_FILE, map_id, map_name, mode, drawings,
            scheme_name=scheme_name, description=description,
            section='tactic' if getattr(self.app, 'active_view', 'maps') == 'tactic' else 'maps')
        if ok:
            self.app.status_label.config(text=f"Saved: {scheme_name}", bg="#1a3322")
            if hasattr(self.app, '_refresh_saved_schemes_list'):
                self.app._refresh_saved_schemes_list()
            return True, result_text
        self.app.status_label.config(text=f"Save error: {result_text}", bg="#332222")
        return False, result_text

    def _choose_save_action(self):
        self._lift_self()
        import config
        map_id = self.app.current_map_eng
        if not map_id:
            return False
        map_name = config.MAP_NAMES_EN.get(map_id, map_id)
        drawings = self.app.painter.drawings
        if map_id not in drawings or not drawings[map_id]:
            dialog_utils.dark_messagebox(self.app.root, "Save", "No drawings to save.", is_error=True)
            return False

        es = getattr(self.app, '_editing_scheme', None)
        # Режим прив'язаної схеми, а не UI-фільтр — інакше при авто-скиді
        # selected_battle_mode під час бою створюється дублікат під іншим режимом
        mode = self.app.scheme_save_mode()
        default_name = (es.get('name') if es and es.get('name') else f"{map_name} [{mode}]")
        # Діалог сам валідує: name+desc обов'язкові + user-wide унікальність назви
        exclude_id = es.get('drawing_id') if es and es.get('drawing_id') else None
        result = self._ask_scheme_name_desc('save_scheme_title', default_name,
                                            exclude_id=exclude_id)
        if not result:
            return False
        scheme_name, description = result

        ok, _text = self._save_scheme_named(scheme_name, description)
        return ok

    def _show_choice_inline(self, title, btn1_text, btn1_cmd, btn2_text, btn2_cmd):
        for w in self._choice_frame.winfo_children():
            w.destroy()
        tk.Label(self._choice_frame, text=title, bg="#333", fg="#ccc",
                 font=("Arial", 8)).pack(fill="x", padx=6, pady=(4, 2))
        bf = tk.Frame(self._choice_frame, bg="#333")
        bf.pack(pady=(0, 4))
        tk.Button(bf, text=btn1_text, bg="#446644", fg="#cfc", bd=0,
                  font=("Arial", 8, "bold"), padx=10, pady=3, command=btn1_cmd).pack(side="left", padx=2)
        tk.Button(bf, text=btn2_text, bg="#446644", fg="#cfc", bd=0,
                  font=("Arial", 8, "bold"), padx=10, pady=3, command=btn2_cmd).pack(side="left", padx=2)
        tk.Button(bf, text="✕", bg="#333", fg="#888", bd=0,
                  font=("Arial", 8), command=self._hide_choice_inline).pack(side="left", padx=6)
        self._choice_frame.pack(fill="x", padx=6, pady=4, before=self._status_lbl)

    def _hide_choice_inline(self):
        self._choice_frame.pack_forget()

    def _fetch_existing_comments(self, map_ids):
        try:
            import firebase_reporter
            import requests
            url = firebase_reporter._rtdb_url("schemes.json")
            r = requests.get(url, timeout=10)
            if r.status_code != 200:
                return set()
            data = r.json()
            if not data or not isinstance(data, dict):
                return set()
            existing = set()
            for item in data.values():
                if not isinstance(item, dict):
                    continue
                mid = item.get("map_id", "")
                com = item.get("comment", "")
                if mid in map_ids:
                    existing.add((mid, com))
            return existing
        except Exception:
            return set()

    def _publish(self):
        self._lift_self()
        if not firebase_identity.is_registered():
            self._show_custom_message(
                self.app.t('ui', 'publish_map'),
                self.app.t('ui', 'publish_register_first'))
            return
        if not self.app.current_map_eng:
            return
        drawings = self.painter.drawings.get(self.app.current_map_eng, [])
        if not drawings:
            self._show_custom_message(
                self.app.t('ui', 'publish_map'),
                self.app.t('ui', 'publish_no_drawings'))
            return

        import config
        map_name = config.MAP_NAMES_EN.get(self.app.current_map_eng, self.app.current_map_eng)
        existing = self._fetch_existing_comments({self.app.current_map_eng})
        desc = self._ask_publish_description(
            map_name, existing_comments=existing,
            map_id=self.app.current_map_eng)
        if desc is None:
            return
        desc_en = self._translate_to_english(desc)

        def on_done(ok, msg):
            if ok:
                self.after(0, lambda: self._show_custom_message(
                    self.app.t('ui', 'publish_map'),
                    self.app.t('ui', 'publish_done')))
            else:
                self.after(0, lambda: self._show_custom_message(
                    self.app.t('ui', 'publish_map'),
                    self.app.t('ui', 'publish_error').format(msg=msg),
                    is_error=True))

        pub_ok, pub_err = publish_public_scope(
            self.app, self.painter, "map", desc_en,
            wait=False, on_done=on_done)
        if not pub_ok:
            self.after(0, lambda e=pub_err: self._show_custom_message(
                self.app.t('ui', 'publish_map'),
                self.app.t('ui', 'publish_error').format(msg=e),
                is_error=True))

    def _publish_all(self):
        import config
        self._lift_self()
        if not firebase_identity.is_registered():
            self._show_custom_message(
                self.app.t('ui', 'publish_all'),
                self.app.t('ui', 'publish_register_first'))
            return

        maps_with = {k: v for k, v in self.painter.drawings.items()
                     if isinstance(v, list) and len(v) > 0}
        if not maps_with:
            self._show_custom_message(
                self.app.t('ui', 'publish_all'),
                self.app.t('ui', 'publish_no_drawings_all'))
            return

        existing = self._fetch_existing_comments({"all_maps"})
        desc = self._ask_publish_description(
            "All Maps", count=len(maps_with),
            existing_comments=existing, map_ids={"all_maps"})
        if desc is None:
            return
        desc_en = self._translate_to_english(desc)

        def on_done(ok, msg):
            self.after(0, lambda: self._show_publish_all_result(
                {"ok": 1 if ok else 0, "errors": 0 if ok else 1, "total": 1}))

        pub_ok, pub_err = publish_public_scope(
            self.app, self.painter, "all", desc_en,
            wait=False, on_done=on_done)
        if not pub_ok:
            self.after(0, lambda e=pub_err: self._show_custom_message(
                self.app.t('ui', 'publish_all'),
                self.app.t('ui', 'publish_error').format(msg=e),
                is_error=True))

    def _ask_publish_description(self, name, count=0, existing_comments=None,
                                  map_id=None, map_ids=None):
        title = self.app.t('ui', 'publish_map') if count == 0 else self.app.t('ui', 'publish_all')
        dlg, hdr = dialog_utils.make_custom_dialog(self.app.root, title)
        dialog_utils._DragHelper(dlg, hdr)
        dlg.grab_set()
        dlg.lift()
        dlg.focus_force()

        if count:
            lbl_text = self.app.t('ui', 'publish_publishing_all').format(count=count)
        else:
            lbl_text = self.app.t('ui', 'publish_publishing').format(name=name)
        tk.Label(dlg, text=lbl_text, bg="#222", fg="#ffaa00",
                 font=("Arial", 9, "bold")).pack(padx=16, pady=(12, 6))

        tk.Label(dlg, text=self.app.t('ui', 'publish_desc_hint'),
                 bg="#222", fg="#888", font=("Arial", 8),
                 anchor="w").pack(fill="x", padx=16)

        err_lbl = tk.Label(dlg, text="", bg="#222", fg="#ff6666",
                           font=("Arial", 8), anchor="w", wraplength=360)
        err_lbl.pack(fill="x", padx=16)
        err_lbl.pack_forget()

        text_w = tk.Text(dlg, height=3, width=40, bg="#111", fg="white",
                          insertbackground="white", bd=1, relief="solid",
                          wrap="word", font=("Arial", 9))
        text_w.pack(padx=16, pady=(2, 8))

        def clear_error():
            text_w.config(bg="#111")
            err_lbl.pack_forget()

        text_w.bind("<KeyRelease>", lambda e: clear_error())

        result = [None]

        def on_ok():
            desc = text_w.get("1.0", "end-1c").strip()
            if not desc:
                text_w.config(bg="#331111")
                err_lbl.config(text=self.app.t('ui', 'publish_desc_required'))
                err_lbl.pack(fill="x", padx=16)
                return
            desc_en = self._translate_to_english(desc)

            if existing_comments is not None:
                check_ids = [map_id] if map_id else (map_ids or set())
                for mid in check_ids:
                    if (mid, desc_en) in existing_comments:
                        text_w.config(bg="#331111")
                        err_lbl.config(text=self.app.t('ui', 'publish_duplicate_error'))
                        err_lbl.pack(fill="x", padx=16)
                        return

            result[0] = desc
            dlg.destroy()

        def on_cancel():
            result[0] = None
            dlg.destroy()

        bf = tk.Frame(dlg, bg="#222")
        bf.pack(pady=(0, 12))
        tk.Button(bf, text=self.app.t('ui', 'publish_cancel'), bg="#444", fg="#aaa", bd=0,
                  font=("Arial", 9), padx=12, pady=4, command=on_cancel).pack(side="left", padx=4)
        tk.Button(bf, text=self.app.t('ui', 'publish_confirm'), bg="#446644", fg="#cfc", bd=0,
                  font=("Arial", 9, "bold"), padx=12, pady=4, command=on_ok).pack(side="left", padx=4)

        self._center_on_root(dlg)
        self.wait_window(dlg)
        return result[0]

    def _publish_to_group(self):
        """Публікує поточну мапу в активну групу (upsert — якщо схема для цієї мапи вже є, оновлює)."""
        self._lift_self()
        if not firebase_identity.is_registered():
            self._show_custom_message(
                self.app.t('ui', 'publish_map'),
                self.app.t('ui', 'publish_register_first'))
            return
        active_group = getattr(self.app, 'active_group_id', None)
        if not active_group or active_group == firebase_groups.PUBLIC_GROUP_ID:
            self._show_custom_message("Publish", "Select a closed group in the group bar first.")
            return
        if not self.app.current_map_eng:
            return
        drawings = self.painter.drawings.get(self.app.current_map_eng, [])
        if not drawings:
            self._show_custom_message(
                self.app.t('ui', 'publish_map'),
                self.app.t('ui', 'publish_no_drawings'))
            return

        groups = getattr(self.app, '_cached_groups', {})
        ginfo = groups.get(active_group, {})
        group_name = ginfo.get("name", "?") if isinstance(ginfo, dict) else "?"

        # Role check (safety guard)
        my_role = ginfo.get("role", "") if isinstance(ginfo, dict) else ""
        if my_role != "officer":
            self._show_custom_message(
                self.app.t('ui', 'publish_map'),
                "Only officer can publish.")
            return

        import config
        map_name = config.MAP_NAMES_EN.get(self.app.current_map_eng, self.app.current_map_eng)

        # Description dialog
        existing = self._fetch_existing_comments({self.app.current_map_eng})
        desc = self._ask_publish_description(
            map_name, existing_comments=existing,
            map_id=self.app.current_map_eng)
        if desc is None:
            return
        desc_en = self._translate_to_english(desc)

        res = publish_group_scope(self.app, self.painter, "map",
                                  desc, desc_en)
        if res.get("ok"):
            mode = res.get("mode")
            gname = res.get("group_name", "?")
            msg = (f"Updated scheme for \"{gname}\"!" if mode == "updated"
                   else f"Published to \"{gname}\"!")
            self._refresh_linked_schemes_list()
            self.after(0, lambda m=msg: self._show_custom_message(
                "Publish", m))
        else:
            err = str(res.get("error") or "?")
            self.after(0, lambda e=err: self._show_custom_message(
                "Publish Error", e, is_error=True))

    def _publish_all_to_group(self):
        """Публікує всі мапи з малюнками в активну групу (upsert per map)."""
        self._lift_self()
        if not firebase_identity.is_registered():
            self._show_custom_message(
                self.app.t('ui', 'publish_all'),
                self.app.t('ui', 'publish_register_first'))
            return
        active_group = getattr(self.app, 'active_group_id', None)
        if not active_group or active_group == firebase_groups.PUBLIC_GROUP_ID:
            self._show_custom_message("Publish", "Select a closed group first.")
            return

        maps_with = {k: v for k, v in self.painter.drawings.items()
                     if isinstance(v, list) and len(v) > 0}
        if not maps_with:
            self._show_custom_message(
                self.app.t('ui', 'publish_all'),
                self.app.t('ui', 'publish_no_drawings_all'))
            return

        groups = getattr(self.app, '_cached_groups', {})
        ginfo = groups.get(active_group, {})
        # Role check (safety guard)
        my_role = ginfo.get("role", "") if isinstance(ginfo, dict) else ""
        if my_role != "officer":
            self._show_custom_message(
                self.app.t('ui', 'publish_all'),
                "Only officer can publish.")
            return

        group_name = ginfo.get("name", "?") if isinstance(ginfo, dict) else "?"

        # Description dialog (one for all maps)
        existing = self._fetch_existing_comments({"all_group"})
        desc = self._ask_publish_description(
            group_name, count=len(maps_with),
            existing_comments=existing, map_ids={"all_group"})
        if desc is None:
            return
        desc_en = self._translate_to_english(desc)

        res = publish_group_scope(self.app, self.painter, "all",
                                  desc, desc_en)
        if res.get("published"):
            self._refresh_linked_schemes_list()
        self._show_publish_all_result({
            "ok": res.get("published", 0),
            "errors": res.get("errors", 0),
            "total": res.get("total", 0),
        })

    def _translate_to_english(self, text):
        if not text:
            return ""
        try:
            from deep_translator import GoogleTranslator
            return GoogleTranslator(source='auto', target='en').translate(text)
        except Exception:
            return text

    def _center_on_root(self, dlg):
        self.app.root.update_idletasks()
        rx = self.app.root.winfo_x()
        ry = self.app.root.winfo_y()
        rw = self.app.root.winfo_width()
        rh = self.app.root.winfo_height()
        dlg.update_idletasks()
        dw = dlg.winfo_reqwidth()
        dh = dlg.winfo_reqheight()
        x = rx + max(0, (rw - dw) // 2)
        y = ry + max(0, (rh - dh) // 2)
        dlg.geometry(f"+{x}+{y}")

    def _show_custom_message(self, title, message, is_error=False):
        dlg, hdr = dialog_utils.make_custom_dialog(self.app.root, title)
        dialog_utils._DragHelper(dlg, hdr)
        dlg.grab_set()
        dlg.lift()
        dlg.focus_force()
        tk.Label(dlg, text=title, bg="#222", fg="#ffaa00",
                 font=("Arial", 10, "bold")).pack(padx=20, pady=(14, 6))
        tk.Label(dlg, text=message, bg="#222",
                 fg="#ff6666" if is_error else "#cccccc",
                 font=("Arial", 9), wraplength=360, justify="left").pack(padx=20, pady=(4, 12))
        bf = tk.Frame(dlg, bg="#222")
        bf.pack(pady=(0, 12))
        result = [False]
        def on_ok():
            result[0] = True
            dlg.destroy()
        tk.Button(bf, text="OK", bg="#446644" if not is_error else "#664444",
                  fg="#cfc" if not is_error else "#fcc", bd=0,
                  font=("Arial", 9, "bold"), padx=20, pady=4, command=on_ok).pack()
        self._center_on_root(dlg)
        self.wait_window(dlg)
        return result[0]

    def _show_publish_all_result(self, results):
        msg = self.app.t('ui', 'publish_all_result').format(
            ok=results["ok"], errors=results["errors"])
        self._show_custom_message(
            self.app.t('ui', 'publish_all'), msg,
            is_error=results["errors"] > 0)

    def _has_unsaved_drawings(self):
        """Check if current map has drawings that don't match any saved scheme."""
        map_id = getattr(self.app, "current_map_eng", None)
        if not map_id:
            return False
        current = self.painter.drawings.get(map_id, [])
        if not current:
            return False
        import tactics_manager
        import config
        # Спершу ТОЧНИЙ збіг по всіх режимах (не лише UI-фільтр): вміст уже
        # збережено під іншим battle_mode → діалог зайвий.
        if (hasattr(self.app, '_find_exact_scheme_for_canvas')
                and self.app._find_exact_scheme_for_canvas(map_id) is not None):
            return False
        mode = self.app.selected_battle_mode.get()
        existing_schemes = tactics_manager.list_schemes_from_db(config.SCHEMES_FILE, mode=mode)
        current_coords = {tuple(e.get("coords", [])) for e in current}
        for s in existing_schemes:
            if s.get("map_id") != map_id:
                continue
            sc = {tuple(e.get("coords", [])) for e in s.get("elements", [])}
            if current_coords == sc:
                return False
        return True

    def _base_scheme_changed(self, es=None):
        """True if current drawings differ from the stored Base scheme."""
        if es is None:
            es = getattr(self.app, '_editing_scheme', None)
        if not es or not es.get('drawing_id'):
            return False
        map_id = es.get('map_id') or getattr(self.app, "current_map_eng", None)
        if not map_id:
            return False
        current = self.painter.drawings.get(map_id, [])
        import tactics_manager
        import config
        result = tactics_manager.load_scheme_from_db(config.SCHEMES_FILE, es['drawing_id'])
        if not result:
            return bool(current)
        _, elements = result
        cur = {tuple(e.get("coords", [])) for e in current}
        orig = {tuple(e.get("coords", [])) for e in elements}
        return cur != orig

    def _close(self):
        es = getattr(self.app, '_editing_scheme', None)
        if es is None and hasattr(self.app, '_maybe_autoload_displayed_scheme'):
            # es не прив'язана (наприклад, прив'язка відхилилась під час
            # стартового refresh) — остання спроба перед діалогом: canvas
            # належить відображуваній/іншій схемі → es + автосейв, без діалогу.
            try:
                self.app._maybe_autoload_displayed_scheme()
            except Exception as e:
                print(f"[SCHEME] rebind on close failed: {e}")
            es = getattr(self.app, '_editing_scheme', None)
        map_id = getattr(self.app, "current_map_eng", None)
        is_admin = getattr(self.app, '_admin_present', False)
        if es and es.get("name"):
            if es.get('is_base') and not is_admin:
                if self._base_scheme_changed(es):
                    if not self._show_save_or_discard_dialog(force_new_name=True):
                        return
                self.exit_edit_mode()
                self._deactivate_tool()
                self.withdraw()
                self._saved_pos = self.geometry()
                self._save_position()
                return
            current = self.painter.drawings.get(map_id, [])
            if current:
                self._autosave_current_scheme()
            self.exit_edit_mode()
            self._deactivate_tool()
            self.withdraw()
            self._saved_pos = self.geometry()
            self._save_position()
            return
        if self._has_unsaved_drawings():
            if not self._show_save_or_discard_dialog():
                return
        self.exit_edit_mode()
        self._deactivate_tool()
        self.withdraw()
        self._saved_pos = self.geometry()
        self._save_position()

    def _show_save_or_discard_dialog(self, force_new_name=False):
        """Single dialog: name + description + Save / Don't save.
        Returns True if saved (or discarded), False if cancelled."""
        import tactics_manager, config
        map_id = self.app.current_map_eng
        if not map_id:
            return True
        map_name = config.MAP_NAMES_EN.get(map_id, map_id)
        es = getattr(self.app, '_editing_scheme', None)
        # Режим прив'язаної схеми, а не UI-фільтр (авто-скид під час бою
        # створював дублікати: збереження йшло під іншим battle_mode)
        mode = self.app.scheme_save_mode()
        is_admin = getattr(self.app, '_admin_present', False)
        orig_base_name = (es.get('name') if force_new_name and es and es.get('name')
                          else '')
        if force_new_name:
            default_name = f"{orig_base_name} (edited)" if orig_base_name else ""
        else:
            default_name = (es.get('name') if es and es.get('name')
                            else f"{map_name} [{mode}]")

        dlg, hdr = dialog_utils.make_custom_dialog(
            self.app.root, self.app.t('ui', 'save_scheme_title'))
        dialog_utils._DragHelper(dlg, hdr)
        dlg.grab_set()
        bg = "#222"

        warning_var = tk.StringVar()
        warning_lbl = tk.Label(dlg, textvariable=warning_var, bg=bg, fg="#ff4444",
                               font=("Arial", 9, "bold"))

        tk.Label(dlg, text=self.app.t('ui', 'scheme_name_label') + " *", bg=bg, fg="#ffaa00",
                 font=("Arial", 10, "bold")).pack(padx=20, pady=(14, 4), anchor="w")
        name_var = tk.StringVar(value=default_name)
        name_entry = tk.Entry(dlg, textvariable=name_var, font=("Arial", 11),
                              bg="#333", fg="white", insertbackground="white",
                              width=30, relief="flat", bd=4)
        name_entry.pack(padx=20, pady=(0, 8))
        name_entry.select_range(0, "end")
        name_entry.focus_set()

        tk.Label(dlg, text=self.app.t('ui', 'scheme_desc_label') + " *", bg=bg, fg="#aaa",
                 font=("Arial", 9)).pack(padx=20, pady=(0, 4), anchor="w")
        desc_var = tk.StringVar()
        desc_entry = tk.Entry(dlg, textvariable=desc_var, font=("Arial", 10),
                              bg="#333", fg="white", insertbackground="white",
                              width=30, relief="flat", bd=4)
        desc_entry.pack(padx=20, pady=(0, 6))
        tk.Label(dlg, text=self.app.t('ui', 'scheme_fields_hint'), bg=bg, fg="#666",
                 font=("Arial", 8)).pack(padx=20, pady=(0, 2), anchor="w")

        def clear_warning(*_):
            if name_var.get().strip():
                warning_lbl.pack_forget()
                name_entry.config(bg="#333")
                desc_entry.config(bg="#333")
        name_var.trace_add("write", clear_warning)
        desc_var.trace_add("write", clear_warning)

        result = [False]
        saved = [False]

        def on_save():
            name = name_var.get().strip()
            desc = desc_var.get().strip()
            if not name or not desc:
                warning_var.set(self.app.t('ui', 'save_fields_required'))
                warning_lbl.pack(padx=20, pady=(0, 2), anchor="w")
                if not name:
                    name_entry.config(bg="#552222")
                if not desc:
                    desc_entry.config(bg="#552222")
                return
            if force_new_name and name == orig_base_name:
                warning_var.set(self.app.t('ui', 'base_no_overwrite'))
                warning_lbl.pack(padx=20, pady=(0, 2), anchor="w")
                name_entry.config(bg="#552222")
                return
            # user-wide uniqueness: будь-яка мапа/режим, крім поточної схеми
            exclude_id = es.get('drawing_id') if es and es.get('drawing_id') else None
            db = tactics_manager._load_db(config.SCHEMES_FILE)
            for did, s in db.items():
                if exclude_id and did == exclude_id:
                    continue
                if (s.get("scheme_name") or "").strip() == name:
                    dup = s
                    if dup.get('is_base') and not is_admin:
                        warning_var.set(self.app.t('ui', 'base_no_overwrite'))
                    else:
                        warning_var.set(self.app.t('ui', 'scheme_name_duplicate'))
                    warning_lbl.pack(padx=20, pady=(0, 2), anchor="w")
                    name_entry.config(bg="#552222")
                    return
            tactics_manager.save_scheme_to_db(
                config.SCHEMES_FILE, map_id, map_name, mode,
                self.app.painter.drawings,
                scheme_name=name, description=desc_var.get().strip(),
                source='local', section='tactic' if getattr(self.app, 'active_view', 'maps') == 'tactic' else 'maps')
            self.app._editing_scheme = {
                "name": name, "desc": desc_var.get().strip(),
                "map_id": map_id, "is_base": False,
                "battle_mode": mode}
            self.app.status_label.config(text=f"Saved: {name}", bg="#1a3322")
            self.app._refresh_saved_schemes_list()
            result[0] = True
            saved[0] = True
            dlg.destroy()

        def on_discard():
            result[0] = True
            dlg.destroy()

        def on_cancel():
            dlg.destroy()

        bf = tk.Frame(dlg, bg=bg)
        bf.pack(pady=(8, 12))
        tk.Button(bf, text=self.app.t('ui', 'save_btn'), bg="#446644", fg="#cfc",
                  bd=0, font=("Arial", 9, "bold"), padx=15, pady=4,
                  command=on_save).pack(side="left", padx=4)
        tk.Button(bf, text=self.app.t('ui', 'close_dont_save'), bg="#444", fg="#aaa",
                  bd=0, font=("Arial", 9), padx=15, pady=4,
                  command=on_discard).pack(side="left", padx=4)

        name_entry.bind("<Return>", lambda e: on_save())
        name_entry.bind("<Escape>", lambda e: on_cancel())
        dlg.protocol("WM_DELETE_WINDOW", on_cancel)

        dlg.update_idletasks()
        dialog_utils._center_on_root(dlg, self.app.root)
        self.app.root.wait_window(dlg)
        return result[0]

    def show(self):
        self.deiconify()
        po = self.app._po_win if hasattr(self.app, '_po_win') else self.app.root
        self.lift(aboveThis=po)
        self.transient(self.app.root)
        self.focus_force()
        self.update_idletasks()
        if self._saved_pos:
            self.geometry(self._saved_pos)
        self._refresh_linked_schemes_list()
        self._sync_tool_state()
        self.after(100, self._lift_self)


    def _sync_tool_state(self):
        active = self.painter.active_tool
        if not active:
            self._active_tool_code = None
            self._palette_compact_geo = None
        elif active in ("select", "move"):
            # Гілки select/move були відсутні: _active_tool_code лишався
            # старим (наприклад, від підсвітки виділення) → кнопки брехали.
            self._active_tool_code = active
        elif active == "marker":
            self._active_tool_code = "marker"
        elif active == "arrow":
            self._active_tool_code = "arrow"
        elif active == "brush":
            self._active_tool_code = "brush"
        elif active == "text":
            # Не спалювати вибраний POI-код (tree/інша іконка): 0x2B — лише
            # якщо поточний код не є валідним poi (не int і не "tree").
            if not (isinstance(self._active_tool_code, int)
                    or self._active_tool_code == "tree"):
                self._active_tool_code = 0x2B
        self._update_toolbar_buttons()

    def _drag_start(self, event):
        self._drag_data["x"] = event.x
        self._drag_data["y"] = event.y

    def _drag_move(self, event):
        x = self.winfo_x() + event.x - self._drag_data["x"]
        y = self.winfo_y() + event.y - self._drag_data["y"]
        self.geometry(f"+{x}+{y}")

    def _drag_stop(self, event):
        self._saved_pos = self.geometry()
        self._save_position()

    def _save_position(self):
        try:
            geo = self.geometry()
            import re
            m = re.match(r'(\d+)x(\d+)[+](-?\d+)[+](-?\d+)', geo)
            if m:
                px, py = int(m.group(3)), int(m.group(4))
                self.app.settings["palette_x"] = px
                self.app.settings["palette_y"] = py
                self.app.save_settings()
        except Exception:
            pass

    def _restore_position(self):
        try:
            px = self.app.settings.get("palette_x", 100)
            py = self.app.settings.get("palette_y", 100)
            self.geometry(f"580x520+{px}+{py}")
            self._saved_pos = f"580x520+{px}+{py}"
        except Exception:
            self.geometry("+100+100")

    # --- Public API ---

    _UKR_TO_EN_CLASS = {"ЛТ": "LT", "СТ": "MT", "ТТ": "HT", "ПТ": "TD", "САУ": "SPG"}

    def load_object(self, obj):
        self._loading_obj = True
        try:
            self._edit_obj = obj
            raw_classes = obj.get("classes", [])
            en_classes = {self._UKR_TO_EN_CLASS.get(c, c) for c in raw_classes}
            for k, v in self.class_vars.items():
                v.set(k in en_classes)
            self.text_var.set(obj.get("text", ""))
            self.current_color = obj.get("color", "#ffaa00")
            self._color_preview.config(fg=self.current_color)
            self._thickness_var.set(obj.get("thickness", 3))
            self._size_var.set(obj.get("scale", 1.0))
            self._update_color_buttons()
            self._update_sliders_state()

            # Індикатор виділення (#2016) — БЕЗУМОВНА підсвітка типу об'єкта.
            # З розділеними станами (_sel_code ≠ _active_tool_code) вона більше
            # не перекриває стан активного інструмента і не вмикає його.
            if obj["type"] == "text":
                poi_data = obj.get("poi", [])
                if isinstance(poi_data, str):
                    if poi_data.startswith("xvm_"):
                        poi_data = [int(poi_data.split("_")[1], 16)]
                    else:
                        poi_data = []
                # Точне збереження poi об'єкта для редагування: _write_to_object
                # поверне його БЕЗ змін (раніше порожній poi отримував 0x2B,
                # а активний інструмент міг стерти poi → "елементи, яких я не ставив").
                self._sel_poi = list(poi_data)
                if "tree" in poi_data:
                    self._highlight_toolbar_button("tree")
                elif poi_data:
                    code = poi_data[0] if isinstance(poi_data[0], int) else 0x2B
                    self._highlight_toolbar_button(code)
                else:
                    self._sel_poi = []
                    self._highlight_toolbar_button(0x2B)
            else:
                self._sel_poi = None
                if obj["type"] == "arrow":
                    self._highlight_toolbar_button("arrow")
                elif obj["type"] == "brush":
                    self._highlight_toolbar_button("brush")
                else:
                    self._highlight_toolbar_button("marker")
            self._del_btn.config(state="normal", bg="#cc3333", fg="white")
            if obj["type"] == "marker":
                label = self.app.t('ui', 'status_editing_marker')
            elif obj["type"] == "arrow":
                label = self.app.t('ui', 'status_editing_arrow')
            elif obj["type"] == "brush":
                label = self.app.t('ui', 'status_editing_brush')
                self._arrow_start_var.set(obj.get("arrow_start", False))
                self._arrow_end_var.set(obj.get("arrow_end", False))
                self._brush_frame.pack(fill="x", before=self._sep4)
            else:
                label = self.app.t('ui', 'status_editing_text')
            self._status_lbl.config(text=f"{label}")
        finally:
            self._loading_obj = False

    def set_status(self, text):
        """Оновлення статус-рядка палітри (буфер обміну тощо)."""
        try:
            self._status_lbl.config(text=text)
        except Exception:
            pass

    def _on_clipboard_key(self, event=None):
        p = getattr(self, "painter", None)
        if p:
            return p._on_clipboard_key(event)
        return None

    def _on_escape_key(self, event=None):
        p = getattr(self, "painter", None)
        if p:
            return p.on_escape_deselect(event)
        return None

    def _on_tool_hotkey(self, event=None):
        p = getattr(self, "painter", None)
        if p:
            return p._on_tool_hotkey(event)
        return None

    def _on_delete_key(self, event=None):
        p = getattr(self, "painter", None)
        if p:
            return p._on_delete_key(event)
        return None

    def _on_alt_press(self, event=None):
        p = getattr(self, "painter", None)
        if p:
            return p._on_alt_press(event)
        return None

    def _on_alt_release(self, event=None):
        p = getattr(self, "painter", None)
        if p:
            return p._on_alt_release(event)
        return None

    def exit_edit_mode(self):
        if self._edit_obj is None:
            return
        self._write_to_object(self._edit_obj)
        self.painter.redraw()
        self.painter.save_drawings()
        self._edit_obj = None
        self.painter._editing_idx = -1
        # Скид індикатора ВИДІЛЕННЯ (не активного інструмента — сталість Етап 3).
        self._sel_code = None
        self._sel_poi = None
        # _active_tool_code торкаємось лише коли інструмент реально неактивний
        # (інваріант: тоді він і так None; оновлення — для візуалу кнопок).
        if not self.painter.active_tool:
            self._active_tool_code = None
            self.painter.set_tool(None)
        self._update_toolbar_buttons()
        self._del_btn.config(state="disabled", bg="#555555", fg="#888888")
        self._brush_frame.pack_forget()
        self._status_lbl.config(text="")
        self._update_sliders_state()

    def _write_to_object(self, obj):
        obj["classes"] = [k for k, v in self.class_vars.items() if v.get()]
        obj["text"] = self.text_var.get()
        obj["color"] = self.current_color
        obj["thickness"] = self._thickness_var.get()
        obj["scale"] = self._size_var.get()
        if obj.get("type") == "text":
            if self._edit_obj is obj and self._sel_poi is not None:
                # Редагування існуючого об'єкта: повертаємо його ОРИГІНАЛЬНИЙ
                # poi (з load_object), не залежно від активного інструмента —
                # фікс стирання poi (збій «елементи змінилися самі»).
                obj["poi"] = list(self._sel_poi)
            elif self._active_tool_code == "tree":
                obj["poi"] = ["tree"]
            elif isinstance(self._active_tool_code, int):
                obj["poi"] = [self._active_tool_code]
            else:
                obj["poi"] = []
        elif obj.get("type") == "brush":
            obj["arrow_start"] = self._arrow_start_var.get()
            obj["arrow_end"] = self._arrow_end_var.get()
        elif obj.get("type") in ("marker", "arrow"):
            coords = obj.get("coords", [])
            cw = self.painter.canvas.winfo_width()
            ch = self.painter.canvas.winfo_height()
            sc = min(cw, ch) / 800.0 if cw >= 10 and ch >= 10 else 1.0
            if obj.get("text") and not obj.get("text_coords") and len(coords) >= 4:
                obj["text_coords"] = [
                    (coords[0] + coords[2]) / 2,
                    (coords[1] + coords[3]) / 2 - int(10 * sc) / max(ch, 1),
                ]

    def apply_to_new_object(self, obj, cw, ch):
        self._write_to_object(obj)
        if obj.get("type") == "brush":
            pass
        elif obj.get("type") in ("marker", "arrow"):
            sc = min(cw, ch) / 800.0 if cw >= 10 and ch >= 10 else 1.0
            coords = obj.get("coords", [])
            if obj.get("text") and not obj.get("text_coords") and len(coords) >= 4:
                obj["text_coords"] = [
                    (coords[0] + coords[2]) / 2,
                    (coords[1] + coords[3]) / 2 - int(10 * sc) / max(ch, 1),
                ]

    # --- Download Community Schemes ---

    def _show_download_dialog(self):
        self._lift_self()
        self._hide_choice_inline()
        self._download_result = None
        for w in self._download_frame.winfo_children():
            w.destroy()
        # Список НАД груповими кнопками (логіка вікна: групи внизу палітри).
        # Висота списку фіксована (pack_propagate False) — контент (фільтри +
        # tree + кнопки Download/Cancel) скролиться всередині своєї зони і
        # не виштовхує групове меню за межі вікна.
        self._download_frame.pack(fill="x", padx=6, pady=4, before=self._status_lbl)
        self._download_frame.pack_propagate(False)
        try:
            self._palette_compact_geo = self.geometry()
        except Exception:
            self._palette_compact_geo = None
        self._resize_for_download()
        bg = "#222"
        tk.Label(self._download_frame, text=self.app.t('ui', 'download_loading'),
                 bg=bg, fg="#888", font=("Arial", 9)).pack(padx=10, pady=10)
        import threading
        t = threading.Thread(target=self._download_populate, daemon=True)
        t.start()

    def _resize_for_download(self):
        """Висота палітри = контент БЕЗ списку (base_h, включно з груповими
        кнопками внизу) + фіксована зона списку (dl_h, контент у скролі).
        Вікно тримається в межах екрана і піднімається, якщо виходить за низ."""
        try:
            self.update_idletasks()
            base_h = self.winfo_reqheight()
            sh = self.winfo_screenheight()
            max_h = sh - 40
            dl_h = min(320, max(180, max_h - base_h))
            self._download_frame.configure(height=dl_h)
            target_h = min(base_h + dl_h, max_h)
            if target_h < 300:
                target_h = 300
            g = self.geometry()
            import re
            m = re.match(r'^(\d+)x(\d+)(.*)$', g)
            rest = m.group(3) if m else ""
            x, y = 0, 0
            m2 = re.match(r'^[+](-?\d+)[+](-?\d+)$', rest)
            if m2:
                x, y = int(m2.group(1)), int(m2.group(2))
            if y + target_h > sh:
                y = max(20, sh - target_h - 40)
            self.geometry(f"580x{target_h}+{x}+{y}")
        except Exception:
            pass

    def _hide_download_inline(self):
        self._download_frame.pack_forget()
        if self._palette_compact_geo:
            try:
                self.geometry(self._palette_compact_geo)
            except Exception:
                pass
        self._adapt_palette_height()

    def _download_populate(self):
        try:
            schemes = {}
            public = firebase_drawings.get_all_schemes()
            for sid, sdata in public.items():
                sdata["_source"] = "public"
                schemes[sid] = sdata

            user_groups = firebase_groups.get_user_groups()
            for gid in user_groups:
                if gid == firebase_groups.PUBLIC_GROUP_ID:
                    continue
                group_schemes = firebase_groups.get_group_schemes(gid)
                for sid, sdata in group_schemes.items():
                    sdata["_source"] = gid
                    schemes[f"{gid}__{sid}"] = sdata
        except Exception as e:
            print(f"[PALETTE] Download populate error: {e}")
            schemes = {}
        self.after(0, lambda: self._build_download_ui(schemes))

    def _build_download_ui(self, schemes):
        bg = "#222"
        for w in self._download_frame.winfo_children():
            w.destroy()

        if not schemes:
            tk.Label(self._download_frame, text=self.app.t('ui', 'download_no_schemes'),
                     bg=bg, fg="#ff6666", font=("Arial", 9)).pack(padx=20, pady=20)
            tk.Button(self._download_frame, text="OK", bg="#444", fg="white", bd=0,
                      font=("Arial", 9), command=self._hide_download_inline).pack(pady=(0, 12))
            return

        groups = getattr(self.app, '_cached_groups', {})
        group_names = {firebase_groups.PUBLIC_GROUP_ID: "Public"}
        for gid, ginfo in groups.items():
            if isinstance(ginfo, dict):
                group_names[gid] = ginfo.get("name", gid)
            else:
                group_names[gid] = gid

        items = []
        for sid, data in schemes.items():
            map_id = data.get("map_id", "")
            map_name = data.get("map_name", "")
            author = data.get("author_nickname", "")
            created = (data.get("created_at") or "")[:10]
            el_count = data.get("element_count", 0)
            comment = (data.get("comment_en") or data.get("comment") or "")[:40]
            source = data.get("_source", "public")
            source_name = group_names.get(source, source)
            items.append({
                "scheme_id": sid,
                "map_id": map_id,
                "map_name": map_name,
                "author": author,
                "created": created,
                "comment": comment,
                "el_count": el_count,
                "elements": data.get("elements", []),
                "source": source,
                "source_name": source_name,
                "author_user_id": data.get("author_id", ""),
            })

        items.sort(key=lambda x: x.get("created", ""), reverse=True)

        unique_maps = sorted(set(it["map_name"] for it in items if it["map_name"]))
        unique_authors = sorted(set(it["author"] for it in items if it["author"]))
        unique_sources = sorted(set(it["source_name"] for it in items if it["source_name"]))
        pub_label = group_names.get(firebase_groups.PUBLIC_GROUP_ID, "Public")
        if pub_label not in unique_sources:
            unique_sources.insert(0, pub_label)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview", background="#1a1a1a", foreground="#cccccc",
                        fieldbackground="#1a1a1a", bordercolor="#333", arrowcolor="#888")
        style.configure("Treeview.Heading", background="#1a1a1a", foreground="#aaa",
                        fieldbackground="#1a1a1a", borderwidth=1, relief="solid",
                        bordercolor="#000", lightcolor="#000", darkcolor="#000",
                        padding=(4, 2))
        style.map("Treeview", background=[("selected", "#444")],
                  foreground=[("selected", "white")])
        style.configure("TCombobox", background="#1a1a1a", foreground="#cccccc",
                        fieldbackground="#1a1a1a", arrowcolor="#888")
        style.map("TCombobox", fieldbackground=[("readonly", "#1a1a1a")],
                  foreground=[("readonly", "#cccccc")])
        style.configure("Vertical.TScrollbar", background="#444", troughcolor="#222",
                        gripcount=0, arrowsize=12, relief="flat", borderwidth=0)
        style.map("Vertical.TScrollbar", background=[("active", "#555")])

        all_label = self.app.t('ui', 'download_filter_all')

        ff = tk.Frame(self._download_frame, bg=bg)
        ff.pack(fill="x", padx=8, pady=(6, 2))

        t_ = self.app.t

        tk.Label(ff, text=t_('ui', 'download_filter_map') + ":", bg=bg, fg="#aaa", font=("Arial", 8, "bold")).pack(side="left", padx=(0, 2))
        map_filter_var = tk.StringVar(value=all_label)
        map_filter_cb = tk.ttk.Combobox(ff, textvariable=map_filter_var,
                                         values=[all_label] + unique_maps,
                                         state="readonly", width=18, font=("Arial", 8))
        map_filter_cb.pack(side="left", padx=4)
        map_filter_var.trace("w", lambda *a: _do_filter())

        tk.Label(ff, text=t_('ui', 'download_filter_author') + ":", bg=bg, fg="#aaa", font=("Arial", 8, "bold")).pack(side="left", padx=(8, 2))
        author_filter_var = tk.StringVar(value=all_label)
        author_filter_cb = tk.ttk.Combobox(ff, textvariable=author_filter_var,
                                              values=[all_label] + unique_authors,
                                              state="readonly", width=14, font=("Arial", 8))
        author_filter_cb.pack(side="left", padx=4)
        author_filter_var.trace("w", lambda *a: _do_filter())

        # ── Second filter row: search only ──
        ff2 = tk.Frame(self._download_frame, bg=bg)
        ff2.pack(fill="x", padx=8, pady=(0, 2))

        tk.Label(ff2, text="\U0001F50D", bg=bg, fg="#888", font=("Arial", 9)).pack(side="left", padx=(0, 4))
        search_var = tk.StringVar()
        search_entry = tk.ttk.Entry(ff2, textvariable=search_var, font=("Arial", 8), width=24)
        search_entry.pack(side="left", padx=(0, 8))
        search_var.trace("w", lambda *a: _do_filter())

        tf = tk.Frame(self._download_frame, bg=bg)
        tf.pack(fill="both", expand=True, padx=8, pady=4)

        columns = ("map", "mode", "comment", "author", "date", "preview")
        tree = tk.ttk.Treeview(tf, columns=columns, show="tree headings",
                                height=7, selectmode="browse")
        tree.heading("#0", text="")
        tree.heading("map", text=t_('ui', 'download_col_map'))
        tree.heading("mode", text="Mode")
        tree.heading("comment", text=t_('ui', 'download_col_comment'))
        tree.heading("author", text=t_('ui', 'download_col_author'))
        tree.heading("date", text=t_('ui', 'download_col_date'))
        tree.heading("preview", text="")
        tree.column("#0", width=30, anchor="center", minwidth=30, stretch=False)
        tree.column("map", width=100)
        tree.column("mode", width=70, anchor="center")
        tree.column("comment", width=140)
        tree.column("author", width=80)
        tree.column("date", width=65)
        tree.column("preview", width=40, anchor="center")

        vsb = tk.ttk.Scrollbar(tf, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        check_vars = {}

        def _do_filter(*args):
            mf = map_filter_var.get()
            af = author_filter_var.get()
            search_text = search_var.get().strip().lower()
            tree.delete(*tree.get_children())
            for it in items:
                if mf != all_label and it["map_name"] != mf:
                    continue
                if af != all_label and it["author"] != af:
                    continue
                if search_text:
                    haystack = f"{it['map_name']} {it['author']} {it['comment']} {it['source_name']}".lower()
                    if search_text not in haystack:
                        continue
                sid = it["scheme_id"]
                is_all = it["map_id"] == "all_maps"
                if sid not in check_vars:
                    check_vars[sid] = tk.BooleanVar(value=False)
                cb_state = "" if not is_all else "disabled"
                has_preview = not is_all
                battle_mode = "—"
                for el in (it.get("elements") or []):
                    if isinstance(el, dict):
                        modes = el.get("modes", [])
                        if modes:
                            battle_mode = modes[0]
                            break
                tree.insert("", "end",
                            text="☐" if not is_all else "",
                            values=(it["map_name"], battle_mode, it["comment"],
                                    it["author"], it["created"],
                                    "Preview" if has_preview else ""),
                            iid=sid, tags=(cb_state,))

        def _toggle_check(event):
            row = tree.identify_row(event.y)
            if not row:
                return
            it = None
            for x in items:
                if x["scheme_id"] == row:
                    it = x
                    break
            if not it:
                return
            region = tree.identify_region(event.x, event.y)
            if region == "tree":
                if it["map_id"] == "all_maps":
                    return
                var = check_vars[row]
                var.set(not var.get())
                tree.item(row, text="☑" if var.get() else "☐")
            elif region == "cell":
                col = tree.identify_column(event.x)
                if col == "#5":
                    self._preview_scheme(it, self._download_frame)

        tree.bind("<ButtonRelease-1>", _toggle_check)

        self._preview_tree = tree

        bf = tk.Frame(self._download_frame, bg=bg)
        bf.pack(fill="x", padx=8, pady=(0, 8))

        def on_download():
            checked = [it for it in items if check_vars.get(it["scheme_id"], tk.BooleanVar(value=False)).get()]
            if not checked:
                sel = tree.selection()
                if sel:
                    checked = [it for it in items if it["scheme_id"] in sel]
            if not checked:
                return
            self._download_result = checked
            self._hide_download_inline()
            for cit in checked:
                self._handle_download_result(cit)
            self._show_custom_message(
                "Download",
                f"Downloaded {len(checked)} scheme(s).")

        def on_cancel():
            self._download_result = None
            self._hide_download_inline()

        tk.Button(bf, text="Cancel", bg="#444", fg="#aaa", bd=0,
                  font=("Arial", 9), padx=12, pady=4, command=on_cancel).pack(side="right", padx=2)
        tk.Button(bf, text="Download", bg="#446688", fg="white", bd=0,
                  font=("Arial", 9, "bold"), padx=12, pady=4, command=on_download).pack(side="right", padx=2)

        _do_filter()

    def apply_download_choice(self, item, choice):
        """Apply a community-download choice (replace | add | link).

        save_pc is handled by the caller (Tk filedialog / browser download).
        Returns {"ok": bool, ...}; shared with the web bridge (Stage 5c).
        """
        painter = self.painter
        map_id = item.get("map_id", "")
        elements = item.get("elements")
        # all_maps-схеми несуть dict {drawings: {...}} — не згортати в []
        # (Tk-версія робила це ДО перевірки is_all_maps і ламала гілку)
        if not isinstance(elements, (list, dict)):
            elements = []
        is_all_maps = (map_id == "all_maps")
        source = item.get("source", "public")
        is_group_scheme = (source != "public")

        if choice == "link":
            if not is_group_scheme:
                return {"ok": False}
            drawing_id = item.get("scheme_id", "")
            if "__" in drawing_id:
                drawing_id = drawing_id.split("__", 1)[1]
            group_scheme = {
                "drawing_id": drawing_id,
                "group_id": source,
                "map_id": map_id,
                "map_name": item.get("map_name", map_id),
                "elements": elements,
                "comment": item.get("comment", ""),
                "updated_at": item.get("updated_at", ""),
                "_synced_at": item.get("updated_at", ""),
            }
            painter._group_schemes[drawing_id] = group_scheme
            painter._scheme_downloaded_at[drawing_id] = item.get("updated_at", "")
            self.app._save_group_schemes_to_cache()
            painter.redraw()
            return {"ok": True, "linked": True, "drawing_id": drawing_id}

        if choice == "replace":
            if is_all_maps and isinstance(elements, dict):
                drawings = elements.get("drawings", {})
                for kid, kdrawings in drawings.items():
                    if isinstance(kdrawings, list):
                        painter.drawings[kid] = kdrawings
            else:
                painter.drawings[map_id] = elements
            painter._undo_stack.clear()
            painter._editing_idx = -1
            self.exit_edit_mode()

        elif choice == "add":
            if is_all_maps and isinstance(elements, dict):
                drawings = elements.get("drawings", {})
                for kid, kdrawings in drawings.items():
                    if not isinstance(kdrawings, list):
                        continue
                    existing = painter.drawings.get(kid, [])
                    painter.drawings[kid] = existing + kdrawings
            else:
                existing = painter.drawings.get(map_id, [])
                painter.drawings[map_id] = existing + elements
        else:
            return {"ok": False}

        painter.data_mgr.save_drawings(painter.drawings)
        painter.redraw()
        return {"ok": True}

    def _handle_download_result(self, item):
        """Called when user selects a scheme to download. Shows choice dialog."""
        painter = self.painter
        map_id = item["map_id"]
        elements = item["elements"]
        if not isinstance(elements, list):
            elements = []

        import config
        is_all_maps = (map_id == "all_maps")
        if is_all_maps and isinstance(elements, dict):
            map_name = "All Maps"
        else:
            map_name = config.MAP_NAMES_EN.get(map_id, item.get("map_name", map_id))

        source = item.get("source", "public")
        is_group_scheme = (source != "public")

        choice = self._choose_download_action(map_name, is_all_maps, is_group_scheme)
        if choice is None:
            return

        if choice == "save_pc":
            import json
            from tkinter import filedialog
            default_name = f"{map_name}_scheme.json"
            fp = filedialog.asksaveasfilename(
                parent=self,
                title=self.app.t('ui', 'download_save_pc'),
                defaultextension=".json",
                initialfile=default_name,
                filetypes=[("JSON", "*.json")],
            )
            if fp:
                data = item.get("elements", []) if not is_all_maps else item.get("elements", {})
                with open(fp, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            return

        result = self.apply_download_choice(item, choice)
        if result.get("linked"):
            self._show_custom_message(
                "Download", f"Scheme linked to group '{item.get('source_name', source)}'.\nIt will auto-sync.")
            self._refresh_linked_schemes_list()


    def _choose_download_action(self, map_name, is_all_maps, is_group_scheme=False):
        """Show choice dialog for download action. Returns 'replace', 'add', 'save_pc', 'link' or None."""
        dlg, hdr = dialog_utils.make_custom_dialog(self.app.root, self.app.t('ui', 'download_confirm_title'))
        dialog_utils._DragHelper(dlg, hdr)
        dlg.grab_set()
        dlg.lift()
        dlg.focus_force()

        tk.Label(dlg, text=self.app.t('ui', 'download_confirm_title'),
                 bg="#222", fg="#ffaa00", font=("Arial", 10, "bold")).pack(padx=20, pady=(14, 6))
        tk.Label(dlg, text=f" {map_name}",
                 bg="#222", fg="#cccccc", font=("Arial", 9), wraplength=360).pack(padx=20, pady=(0, 4))
        if is_group_scheme:
            tk.Label(dlg, text=self.app.t('ui', 'group_scheme_link'),
                     bg="#222", fg="#ffaa00", font=("Arial", 8)).pack(padx=20, pady=(0, 4))
        tk.Label(dlg, text=" ", bg="#222", fg="#888", font=("Arial", 8)).pack(padx=20, pady=(0, 4))

        result = [None]

        def on_replace():
            result[0] = "replace"
            dlg.destroy()

        def on_add():
            result[0] = "add"
            dlg.destroy()

        def on_save():
            result[0] = "save_pc"
            dlg.destroy()

        def on_link():
            result[0] = "link"
            dlg.destroy()

        bf = tk.Frame(dlg, bg="#222")
        bf.pack(pady=(0, 12))
        tk.Button(bf, text=self.app.t('ui', 'download_replace'), bg="#556677", fg="white", bd=0,
                  font=("Arial", 9), padx=12, pady=4, command=on_replace).pack(side="left", padx=4)
        if is_group_scheme:
            tk.Button(bf, text="Link (sync)", bg="#557755", fg="#cfc", bd=0,
                      font=("Arial", 9, "bold"), padx=12, pady=4, command=on_link).pack(side="left", padx=4)
        tk.Button(bf, text=self.app.t('ui', 'download_add'), bg="#446644", fg="#cfc", bd=0,
                  font=("Arial", 9), padx=12, pady=4, command=on_add).pack(side="left", padx=4)
        tk.Button(bf, text=self.app.t('ui', 'download_save_pc'), bg="#444", fg="#aaa", bd=0,
                  font=("Arial", 9), padx=12, pady=4, command=on_save).pack(side="left", padx=4)

        self._center_on_root(dlg)
        self.wait_window(dlg)
        return result[0]

    def _preview_scheme(self, item, parent_dlg):
        if item["map_id"] == "all_maps":
            return
        map_id = item["map_id"]
        elements = item["elements"]
        if not elements:
            return

        # Find map image
        import config
        img_path = os.path.join(config.BASE_DIR, "extracted_maps", f"{map_id}.png")
        if not os.path.exists(img_path):
            img_path = os.path.join(config.BASE_DIR, "maps", map_id.replace(" ", "_"), "map.webp")
            if not os.path.exists(img_path):
                dialog_utils.dark_messagebox(
                    parent_dlg,
                    self.app.t('ui', 'download_preview'),
                    self.app.t('ui', 'download_preview_no_image'))
                return

        from PIL import Image, ImageTk

        pw, ph = 600, 500
        pv = tk.Toplevel(parent_dlg)
        pv.configure(bg="#111")
        pv.overrideredirect(True)
        pv.resizable(False, False)
        pv.transient(parent_dlg)
        pv.attributes("-topmost", True)
        pv.lift()
        pv.focus_force()

        hdr = tk.Frame(pv, bg="#2a2a2a", height=28)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)
        tk.Label(hdr, text=f"Preview: {item['map_name']}", bg="#2a2a2a", fg="white",
                 font=("Arial", 9, "bold")).pack(side="left", padx=8)
        tk.Button(hdr, text="\u2715", bg="#2a2a2a", fg="#aaa", bd=0,
                  font=("Arial", 10), activebackground="#c33", activeforeground="white",
                  command=pv.destroy).pack(side="right", padx=4)

        class _DragHelper:
            def __init__(self, toplevel, frame):
                self.tl = toplevel; self.x = 0; self.y = 0
                frame.bind("<Button-1>", self.start)
                frame.bind("<B1-Motion>", self.drag)
            def start(self, e):
                self.x = e.x_root - self.tl.winfo_rootx()
                self.y = e.y_root - self.tl.winfo_rooty()
            def drag(self, e):
                self.tl.geometry(f"+{e.x_root - self.x}+{e.y_root - self.y}")
        _DragHelper(pv, hdr)

        pv.update_idletasks()
        cv_frame = tk.Frame(pv, bg="#111")
        cv_frame.pack(fill="both", expand=True)
        canvas = tk.Canvas(cv_frame, width=pw, height=ph, bg="#111", highlightthickness=0)
        canvas.pack()

        try:
            img = Image.open(img_path)
            img_w, img_h = img.size
            scale = min(pw / img_w, ph / img_h, 1.0)
            new_w = int(img_w * scale)
            new_h = int(img_h * scale)
            if scale < 1.0:
                img = img.resize((new_w, new_h), Image.LANCZOS)
            pv._photo = ImageTk.PhotoImage(img)
            cx, cy = (pw - new_w) // 2, (ph - new_h) // 2
            canvas.create_image(cx, cy, anchor="nw", image=pv._photo)
            canvas.image = pv._photo
        except Exception:
            dialog_utils.dark_messagebox(pv, "Preview Error", "Could not load map image")
            pv.destroy()
            return

        # Render elements on preview canvas with correct offset
        if isinstance(elements, list):
            map_id_cur = self.app.current_map_eng
            painter = self.app.painter
            if painter:
                painter._render_elements(canvas, elements, pw, ph,
                    offset_x=cx, offset_y=cy, img_w=new_w, img_h=new_h)

        tk.Button(pv, text="Close", bg="#444", fg="white", bd=0,
                  font=("Arial", 9), command=pv.destroy).pack(pady=4)

        self._center_on_root(pv)

    def is_in_edit_mode(self):
        return self._edit_obj is not None

    def has_any_tool_active(self):
        return self._active_tool_code is not None
