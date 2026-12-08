import tkinter as tk
import config

class HelpManager:
    def __init__(self, app):
        self.app = app
        self._help_win = None

    def toggle_overlay(self):
        if self._help_win is not None and self._help_win.winfo_exists():
            self._help_win.destroy()
            self._help_win = None
            return

        self._help_win = tk.Toplevel(self.app.root)
        self._help_win.overrideredirect(True)
        self._help_win.attributes("-topmost", True)
        self._help_win.configure(bg="#1a1a1a")
        self._help_win.grab_set()

        self._drag = {"x": 0, "y": 0}
        self._build_ui()

        self._help_win.update_idletasks()
        w = self._help_win.winfo_reqwidth()
        h = self._help_win.winfo_reqheight()
        cx = self.app.root.winfo_x() + self.app.root.winfo_width() // 2 - w // 2
        cy = self.app.root.winfo_y() + self.app.root.winfo_height() // 2 - h // 2
        sw = self._help_win.winfo_screenwidth()
        sh = self._help_win.winfo_screenheight()
        cx = max(0, min(cx, sw - w - 20))
        cy = max(0, min(cy, sh - h - 20))
        self._help_win.geometry(f"{w}x{h}+{cx}+{cy}")
        self._help_win.focus_force()

    def _drag_start(self, event):
        self._drag["x"] = event.x
        self._drag["y"] = event.y

    def _drag_move(self, event):
        x = self._help_win.winfo_x() + event.x - self._drag["x"]
        y = self._help_win.winfo_y() + event.y - self._drag["y"]
        self._help_win.geometry(f"+{x}+{y}")

    def _make_helpers(self, parent, bg, hotkey_fg, desc_fg, title_fg, hint_fg):
        _r = [0]
        def row(hotkey, desc, first=False, wrap=460):
            p = (6, 0) if first else (0, 0)
            tk.Label(parent, text=hotkey, bg=bg, fg=hotkey_fg, font=("Arial", 9, "bold"),
                     anchor="w").grid(row=_r[0], column=0, sticky="w", pady=p, padx=(0, 8))
            kw = {"text": desc, "bg": bg, "fg": desc_fg, "font": ("Arial", 9),
                   "anchor": "w", "justify": "left"}
            if wrap:
                kw["wraplength"] = wrap
            tk.Label(parent, **kw).grid(row=_r[0], column=1, sticky="w", pady=p)
            _r[0] += 1
        def section(title):
            sep = tk.Frame(parent, bg="#333", height=1)
            sep.grid(row=_r[0], column=0, columnspan=2, sticky="ew", pady=(8, 4))
            _r[0] += 1
            tk.Label(parent, text=title, bg=bg, fg=title_fg, font=("Arial", 9, "bold"),
                     anchor="w").grid(row=_r[0], column=0, columnspan=2, sticky="w", pady=(0, 4))
            _r[0] += 1
        def hint(text):
            tk.Label(parent, text=text, bg=bg, fg=hint_fg, font=("Arial", 8),
                     anchor="w", justify="left", wraplength=700).grid(row=_r[0], column=0, columnspan=2, sticky="w", pady=(0, 2))
            _r[0] += 1
        def frow(fr_left, desc):
            fr_left.grid(row=_r[0], column=0, sticky="w", pady=(6, 0), padx=(0, 8))
            tk.Label(parent, text=desc, bg=bg, fg=desc_fg, font=("Arial", 9), anchor="w",
                     justify="left", wraplength=540).grid(row=_r[0], column=1, sticky="w", pady=(6, 0))
            _r[0] += 1
        def final_sep():
            tk.Frame(parent, bg="#333", height=1).grid(row=_r[0], column=0, columnspan=2, sticky="ew", pady=(8, 4))
            _r[0] += 1
        def sep():
            tk.Frame(parent, bg="#444", height=1).grid(row=_r[0], column=0, columnspan=2, sticky="ew", pady=(2, 2))
            _r[0] += 1
        def close_label(text):
            tk.Label(parent, text=text, bg=bg, fg=hint_fg, font=("Arial", 8)).grid(row=_r[0], column=0, columnspan=2, pady=(0, 4))
            _r[0] += 1
        return row, section, hint, frow, final_sep, sep, close_label

    def _build_ui(self):
        bg = "#1a1a1a"
        hdr_bg = "#2a2a2a"
        hotkey_fg = "#ffffff"
        desc_fg = "#aaaaaa"
        title_fg = "#ffaa00"
        hint_fg = "#666666"

        hdr = tk.Frame(self._help_win, bg=hdr_bg, height=28)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        tk.Label(hdr, text=f"  {self.app.t('ui', 'help_title').format(version=config.load_version())}", bg=hdr_bg, fg=title_fg,
                 font=("Arial", 9, "bold")).pack(side="left")
        tk.Button(hdr, text="\u2715", bg=hdr_bg, fg="#aaa", bd=0,
                  font=("Arial", 8), command=lambda: self.toggle_overlay()).pack(side="right", padx=4)

        hdr.bind("<Button-1>", self._drag_start)
        hdr.bind("<B1-Motion>", self._drag_move)
        hdr.bind("<Enter>", lambda e: hdr.config(cursor="fleur"))

        # Дисклеймер — унизу вікна довідки (як на сплешах)
        tk.Label(self._help_win, text=self.app.t('ui', 'wargaming_disclaimer'),
                 bg=bg, fg="#555555", font=("Arial", 7)).pack(side="bottom", fill="x", pady=(0, 6))

        body = tk.Frame(self._help_win, bg=bg)
        body.pack(fill="both", expand=True, padx=12, pady=(8, 4))

        left_col = tk.Frame(body, bg=bg)
        left_col.pack(side="left", fill="both", expand=True, padx=(0, 6))
        right_col = tk.Frame(body, bg=bg)
        right_col.pack(side="right", fill="both", expand=True, padx=(6, 0))

        l_row, l_section, l_hint, l_frow, l_final, l_sep, l_close = self._make_helpers(
            left_col, bg, hotkey_fg, desc_fg, title_fg, hint_fg)
        r_row, r_section, r_hint, r_frow, r_final, r_sep, r_close = self._make_helpers(
            right_col, bg, hotkey_fg, desc_fg, title_fg, hint_fg)

        # ── LEFT COLUMN ──────────────────────────────────

        l_section(self.app.t('ui', 'help_section_editor'))
        l_row("F10", self.app.t('ui', 'help_f10'), first=True)
        l_hint(self.app.t('ui', 'help_restore_btn'))
        l_row("F1", self.app.t('ui', 'help_f1'))
        l_row(self.app.t('ui', 'help_hotkey_lmb_ctrl'), self.app.t('ui', 'help_drag_window'))
        l_row(self.app.t('ui', 'help_hotkey_lmb_corner'), self.app.t('ui', 'help_grip_resize'))
        l_row("Ctrl + ↑ / ↓", self.app.t('ui', 'help_window_resize'))

        l_section(self.app.t('ui', 'help_section_draw'))
        l_row(self.app.t('ui', 'help_hotkey_lmb_drag'), self.app.t('ui', 'help_lmb_drag'))
        l_row("V", self.app.t('ui', 'help_tool_v'))
        l_row(self.app.t('ui', 'help_hotkey_tool_move'), self.app.t('ui', 'help_tool_move'))
        l_row(self.app.t('ui', 'help_hotkey_shift_lmb'), self.app.t('ui', 'help_multi_select'))
        l_row(self.app.t('ui', 'help_hotkey_arrow_tip'), self.app.t('ui', 'help_ctrl_arrow_drag'))
        l_row(self.app.t('ui', 'help_hotkey_right_click'), self.app.t('ui', 'help_right_click'))
        l_row("Ctrl + ↑", self.app.t('ui', 'help_ctrl_up'))
        l_row("Ctrl + ↓", self.app.t('ui', 'help_ctrl_down'))
        l_row("Del / Esc", self.app.t('ui', 'help_del_esc'))
        l_row("Ctrl + Z", self.app.t('ui', 'help_ctrl_z'))
        l_row("Ctrl + A", self.app.t('ui', 'help_select_all'))
        l_row("Ctrl + C", self.app.t('ui', 'help_copy'))
        l_row("Ctrl + V", self.app.t('ui', 'help_paste'))

        l_section(self.app.t('ui', 'help_section_palette'))
        l_row(self.app.t('ui', 'help_hotkey_row1'), self.app.t('ui', 'help_palette_row1'))
        l_row(self.app.t('ui', 'help_hotkey_row2'), self.app.t('ui', 'help_palette_row2'))
        l_row(self.app.t('ui', 'help_hotkey_size'), self.app.t('ui', 'help_size_slider'))
        l_row(self.app.t('ui', 'help_hotkey_delete'), self.app.t('ui', 'help_palette_delete'))
        l_row(self.app.t('ui', 'help_hotkey_status_row'), self.app.t('ui', 'help_palette_status'))
        l_row(self.app.t('ui', 'help_hotkey_click_empty'), self.app.t('ui', 'help_palette_click_empty'))

        l_section(self.app.t('ui', 'help_section_io'))
        l_row(self.app.t('ui', 'help_hotkey_publish'), self.app.t('ui', 'help_publish_map'))
        l_row(self.app.t('ui', 'help_hotkey_publish_all'), self.app.t('ui', 'help_publish_all'))
        l_row(self.app.t('ui', 'save_btn').upper(), self.app.t('ui', 'help_export'))
        l_row(self.app.t('ui', 'load_btn').upper(), self.app.t('ui', 'help_import'))
        l_final()
        l_close(self.app.t('ui', 'help_close'))

        # ── RIGHT COLUMN ─────────────────────────────────

        r_section(self.app.t('ui', 'help_section_filters'))
        r_row(self.app.t('ui', 'battle_mode_label'), self.app.t('ui', 'help_filter_mode'))
        r_row(self.app.t('ui', 'vehicle_class_label'), self.app.t('ui', 'help_filter_class'))

        r_section(self.app.t('ui', 'help_section_saved_schemes'))
        r_row(self.app.t('ui', 'help_hotkey_scheme_list'), self.app.t('ui', 'help_saved_schemes'))
        r_row(self.app.t('ui', 'new_scheme_btn'), self.app.t('ui', 'help_new_scheme_btn'))
        r_row(self.app.t('ui', 'help_scheme_rclick_key'), self.app.t('ui', 'help_scheme_rclick'))

        r_section(self.app.t('ui', 'help_section_groups'))
        r_row(self.app.t('ui', 'help_group_filter_label'), self.app.t('ui', 'help_group_filter_desc'))
        r_sep()
        fr_gic = tk.Frame(right_col, bg=bg)
        tk.Label(fr_gic, text=chr(0xF0C5), font=("FontAwesome", 10), bg=bg, fg=hotkey_fg).pack(side="left")
        tk.Label(fr_gic, text=" / ", font=("Arial", 9, "bold"), bg=bg, fg=hotkey_fg).pack(side="left")
        tk.Label(fr_gic, text=chr(0xF023), font=("FontAwesome", 10), bg=bg, fg=hotkey_fg).pack(side="left")
        r_frow(fr_gic, self.app.t('ui', 'help_group_token'))
        r_sep()
        r_row(self.app.t('ui', 'group_create'), self.app.t('ui', 'help_group_create_desc'))
        r_sep()
        r_row(self.app.t('ui', 'group_join'), self.app.t('ui', 'help_group_join_desc'))
        r_sep()
        r_row(self.app.t('ui', 'group_manage'), self.app.t('ui', 'help_group_manage_desc'))
        r_sep()
        r_row(self.app.t('ui', 'publish_map'), self.app.t('ui', 'help_group_publish_desc'))
        r_sep()
        r_row(self.app.t('ui', 'community_btn'), self.app.t('ui', 'help_download_community'))
        r_sep()
        r_row(self.app.t('ui', 'help_hotkey_hide'), self.app.t('ui', 'help_scheme_hide'))
        r_sep()
        r_row(self.app.t('ui', 'help_hotkey_link'), self.app.t('ui', 'help_group_link'))
        r_sep()
        r_row(self.app.t('ui', 'btn_delete_group'), self.app.t('ui', 'help_group_delete'))

        r_section(self.app.t('ui', 'help_section_settings'))
        fr_s6 = tk.Frame(right_col, bg=bg)
        tk.Label(fr_s6, text=chr(0xF14A), font=("FontAwesome", 10), bg=bg, fg="#aaa").pack(side="left")
        tk.Label(fr_s6, text=" " + self.app.t('ui', 'auto_update'), font=("Arial", 9, "bold"), bg=bg, fg=hotkey_fg).pack(side="left")
        r_frow(fr_s6, self.app.t('ui', 'help_setting_auto_update'))
        fr_s7 = tk.Frame(right_col, bg=bg)
        tk.Label(fr_s7, text=chr(0xF14A), font=("FontAwesome", 10), bg=bg, fg="#aaa").pack(side="left")
        tk.Label(fr_s7, text=" " + self.app.t('ui', 'launch_on_game_start'), font=("Arial", 9, "bold"), bg=bg, fg=hotkey_fg).pack(side="left")
        r_frow(fr_s7, self.app.t('ui', 'help_setting_launch_on_game_start'))
        fr_s8 = tk.Frame(right_col, bg=bg)
        tk.Label(fr_s8, text=chr(0xF14A), font=("FontAwesome", 10), bg=bg, fg="#aaa").pack(side="left")
        tk.Label(fr_s8, text=" " + self.app.t('ui', 'start_minimized'), font=("Arial", 9, "bold"), bg=bg, fg=hotkey_fg).pack(side="left")
        r_frow(fr_s8, self.app.t('ui', 'help_setting_start_minimized'))
        fr_s9 = tk.Frame(right_col, bg=bg)
        tk.Label(fr_s9, text=chr(0xF14A), font=("FontAwesome", 10), bg=bg, fg="#aaa").pack(side="left")
        tk.Label(fr_s9, text=" " + self.app.t('ui', 'close_with_game'), font=("Arial", 9, "bold"), bg=bg, fg=hotkey_fg).pack(side="left")
        r_frow(fr_s9, self.app.t('ui', 'help_setting_close_with_game'))
        fr_s10 = tk.Frame(right_col, bg=bg)
        tk.Label(fr_s10, text=chr(0xF14A), font=("FontAwesome", 10), bg=bg, fg="#aaa").pack(side="left")
        tk.Label(fr_s10, text=" " + self.app.t('ui', 'set_wot_path'), font=("Arial", 9, "bold"), bg=bg, fg=hotkey_fg).pack(side="left")
        r_frow(fr_s10, self.app.t('ui', 'help_setting_set_wot_path'))
        fr_s11 = tk.Frame(right_col, bg=bg)
        tk.Label(fr_s11, text=chr(0xF14A), font=("FontAwesome", 10), bg=bg, fg="#aaa").pack(side="left")
        tk.Label(fr_s11, text=" " + self.app.t('ui', 'auto_window_size'), font=("Arial", 9, "bold"), bg=bg, fg=hotkey_fg).pack(side="left")
        r_frow(fr_s11, self.app.t('ui', 'help_setting_auto_window_size'))

def web_help_data(app):
    """Дані довідки для web-оверлею (Етап 7). Ті самі ключі app.t, що й
    Tk-оверлей (HelpManager._build_ui) — тримайте обидва блоки синхронними.
    Формат: {title, disclaimer, columns: [[{section}|{row:[hk,desc]}|{hint}]]}"""
    t = lambda k: app.t('ui', k)
    left = [
        {"section": t('help_section_editor')},
        {"row": ["F10", t('help_f10')]},
        {"hint": t('help_restore_btn')},
        {"row": ["F1", t('help_f1')]},
        {"row": [t('help_hotkey_lmb_ctrl'), t('help_drag_window')]},
        {"row": [t('help_hotkey_lmb_corner'), t('help_grip_resize')]},
        {"row": ["Ctrl + \u2191 / \u2193", t('help_window_resize')]},
        {"section": t('help_section_draw')},
        {"row": [t('help_hotkey_lmb_drag'), t('help_lmb_drag')]},
        {"row": ["V", t('help_tool_v')]},
        {"row": [t('help_hotkey_tool_move'), t('help_tool_move')]},
        {"row": [t('help_hotkey_shift_lmb'), t('help_multi_select')]},
        {"row": [t('help_hotkey_arrow_tip'), t('help_ctrl_arrow_drag')]},
        {"row": [t('help_hotkey_right_click'), t('help_right_click')]},
        {"row": ["Ctrl + \u2191", t('help_ctrl_up')]},
        {"row": ["Ctrl + \u2193", t('help_ctrl_down')]},
        {"row": ["Del / Esc", t('help_del_esc')]},
        {"row": ["Ctrl + Z", t('help_ctrl_z')]},
        {"row": ["Ctrl + A", t('help_select_all')]},
        {"row": ["Ctrl + C", t('help_copy')]},
        {"row": ["Ctrl + V", t('help_paste')]},
        {"section": t('help_section_palette')},
        {"row": [t('help_hotkey_row1'), t('help_palette_row1')]},
        {"row": [t('help_hotkey_row2'), t('help_palette_row2')]},
        {"row": [t('help_hotkey_size'), t('help_size_slider')]},
        {"row": [t('help_hotkey_delete'), t('help_palette_delete')]},
        {"row": [t('help_hotkey_status_row'), t('help_palette_status')]},
        {"row": [t('help_hotkey_click_empty'), t('help_palette_click_empty')]},
        {"section": t('help_section_io')},
        {"row": [t('help_hotkey_publish'), t('help_publish_map')]},
        {"row": [t('help_hotkey_publish_all'), t('help_publish_all')]},
        {"row": [t('save_btn').upper(), t('help_export')]},
        {"row": [t('load_btn').upper(), t('help_import')]},
        {"close": t('help_close')},
    ]
    right = [
        {"section": t('help_section_filters')},
        {"row": [t('battle_mode_label'), t('help_filter_mode')]},
        {"row": [t('vehicle_class_label'), t('help_filter_class')]},
        {"section": t('help_section_saved_schemes')},
        {"row": [t('help_hotkey_scheme_list'), t('help_saved_schemes')]},
        {"row": [t('new_scheme_btn'), t('help_new_scheme_btn')]},
        {"row": [t('help_scheme_rclick_key'), t('help_scheme_rclick')]},
        {"section": t('help_section_groups')},
        {"row": [t('help_group_filter_label'), t('help_group_filter_desc')]},
        {"row": [t('group_create'), t('help_group_create_desc')]},
        {"row": [t('group_join'), t('help_group_join_desc')]},
        {"row": [t('group_manage'), t('help_group_manage_desc')]},
        {"row": [t('publish_map'), t('help_group_publish_desc')]},
        {"row": [t('community_btn'), t('help_download_community')]},
        {"row": [t('help_hotkey_hide'), t('help_scheme_hide')]},
        {"row": [t('help_hotkey_link'), t('help_group_link')]},
        {"row": [t('btn_delete_group'), t('help_group_delete')]},
        {"section": t('help_section_settings')},
        {"row": [t('auto_update'), t('help_setting_auto_update')]},
        {"row": [t('launch_on_game_start'), t('help_setting_launch_on_game_start')]},
        {"row": [t('start_minimized'), t('help_setting_start_minimized')]},
        {"row": [t('close_with_game'), t('help_setting_close_with_game')]},
        {"row": [t('set_wot_path'), t('help_setting_set_wot_path')]},
        {"row": [t('auto_window_size'), t('help_setting_auto_window_size')]},
    ]
    return {
        "title": t('help_title').format(version=config.load_version()),
        "disclaimer": t('wargaming_disclaimer'),
        "columns": [left, right],
    }
