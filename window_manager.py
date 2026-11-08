import ctypes
import tkinter as tk
import sys

# Константи для WinAPI
GWL_EXSTYLE = -20
GWL_STYLE = -16
WS_CHILD = 0x40000000
WS_CLIPSIBLINGS = 0x04000000
WS_POPUP = 0x80000000
WS_BORDER = 0x00800000
WS_DLGFRAME = 0x00400000
WS_CAPTION = WS_BORDER | WS_DLGFRAME
WS_SYSMENU = 0x00080000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000

WS_EX_APPWINDOW = 0x00040000
WS_EX_WINDOWEDGE = 0x00000100
WS_EX_CLIENTEDGE = 0x00000200
WS_EX_DLGMODALFRAME = 0x00000001

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

# Обгортки для 32/64-бітних викликів Get/SetWindowLong
is_64bits = sys.maxsize > 2**32

def _get_window_long(hwnd, index):
    if is_64bits:
        func = ctypes.windll.user32.GetWindowLongPtrW
        func.restype = ctypes.c_longlong
        func.argtypes = [ctypes.c_void_p, ctypes.c_int]
    else:
        func = ctypes.windll.user32.GetWindowLongW
        func.restype = ctypes.c_long
        func.argtypes = [ctypes.c_void_p, ctypes.c_int]
    return func(hwnd, index)


def _set_window_long(hwnd, index, new_long):
    if is_64bits:
        func = ctypes.windll.user32.SetWindowLongPtrW
        func.restype = ctypes.c_longlong
        func.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_longlong]
    else:
        func = ctypes.windll.user32.SetWindowLongW
        func.restype = ctypes.c_long
        func.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
    return func(hwnd, index, new_long)

SetWindowPos = ctypes.windll.user32.SetWindowPos
SetWindowPos.restype = ctypes.c_bool
SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]

class WindowManager:
    def __init__(self, app):
        """
        app - це посилання на головний клас WotAssistantHQ.
        """
        self.app = app
        self._last_tomato_size = None
        self._topbar_drag = None  # Зсув курсора від лівого верхнього кута під час drag топбара
        self._topbar_drag_bound = False
        self._grip_start = None  # Знімок геометрії на старті resize
        self._resize_grip = None  # Видима мітка-грип у правому нижньому куті

    def initialize_window(self):
        root = self.app.root
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        cfg_max_w = int(self.app.settings.get("max_window_w", 1000))
        self.app.max_window_w = max(500, min(cfg_max_w, max(500, sw - 40)))
        
        self.app.w = self.app.settings.get("edit_w", 800)
        self.app.w = max(500, min(int(self.app.w), self.app.max_window_w))
        self.app.h = self.app.settings.get("edit_h", self.app.w + 160)
        
        px = self.app.settings.get("edit_x", (sw - self.app.w) // 2)
        py = self.app.settings.get("edit_y", (sh - self.app.h) // 2)
        cx = self.app.settings.get("edit_cx", px + self.app.w // 2)
        cy = self.app.settings.get("edit_cy", py + self.app.h // 2)
        px = max(0, min(int(cx - self.app.w // 2), max(0, sw - self.app.w)))
        py = max(0, min(int(cy - self.app.h // 2), max(0, sh - self.app.h)))
        
        root.geometry(f"{self.app.w}x{self.app.h}+{px}+{py}")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg="black")

    def bind_controls(self, top_bar):
        """Lock-free window controls: drag by the top bar, resize by the corner."""
        self._bind_topbar_drag(top_bar)
        self._create_resize_grip()

    def _bind_topbar_drag(self, top_bar):
        """Drag the borderless window by empty top-bar background (buttons keep clicks)."""
        if self._topbar_drag_bound:
            return
        self._topbar_drag_bound = True

        def attach(widget):
            if isinstance(widget, (tk.Frame, tk.Label)):
                widget.bind("<ButtonPress-1>", self._on_topbar_press, add="+")
                widget.bind("<B1-Motion>", self._on_topbar_motion, add="+")
                widget.bind("<ButtonRelease-1>", self._on_topbar_release, add="+")
            for child in widget.winfo_children():
                attach(child)

        attach(top_bar)

    def _on_topbar_press(self, event):
        if self.app.dialog_open:
            return
        try:
            root = self.app.root
            self._topbar_drag = (event.x_root - root.winfo_x(),
                                 event.y_root - root.winfo_y())
        except Exception:
            self._topbar_drag = None

    def _on_topbar_motion(self, event):
        if self._topbar_drag is None or self.app.dialog_open:
            return
        try:
            root = self.app.root
            x = event.x_root - self._topbar_drag[0]
            y = event.y_root - self._topbar_drag[1]
            root.geometry(f"+{x}+{y}")
        except Exception:
            pass

    def _on_topbar_release(self, event):
        if self._topbar_drag is None:
            return
        self._topbar_drag = None
        self.app.save_settings()
        if hasattr(self.app, '_sync_po_pos'):
            self.app._sync_po_pos()

    @staticmethod
    def _raise_widget(widget):
        # Canvas.tkraise/lift are aliased to tag_raise; raise the window itself.
        widget.tk.call('raise', str(widget))

    def _create_resize_grip(self):
        """Visible bottom-right grip; drag it to resize the window proportionally."""
        if self._resize_grip is not None:
            try:
                if self._resize_grip.winfo_exists():
                    self._raise_widget(self._resize_grip)
                    return
            except Exception:
                pass
        root = self.app.root
        grip = tk.Canvas(root, width=18, height=18, bg="#1a1a1a",
                         highlightthickness=0, bd=0, cursor="size_nw_se")
        for offset in (5, 9, 13, 17):
            grip.create_line(18 - offset, 18, 18, 18 - offset,
                             fill="#888888", width=1)
        grip.place(relx=1.0, rely=1.0, anchor="se")
        self._raise_widget(grip)
        grip.bind("<ButtonPress-1>", self._on_grip_press)
        grip.bind("<B1-Motion>", self._on_grip_motion)
        grip.bind("<ButtonRelease-1>", self._on_grip_release)
        self._resize_grip = grip

    def _min_window_width(self):
        min_w = 500
        fc = getattr(self.app, "filters_container", None)
        if fc is not None:
            try:
                min_w = max(min_w, int(fc.winfo_reqwidth()))
            except Exception:
                pass
        return min_w

    def _max_window_width(self, extra):
        max_w = int(getattr(self.app, "max_window_w", 1000))
        try:
            by_height = self.app.root.winfo_screenheight() - int(extra) - 30
            if by_height > 500:
                max_w = min(max_w, by_height)
        except Exception:
            pass
        return max(500, max_w)

    def _on_grip_press(self, event):
        if self.app.dialog_open:
            return
        try:
            root = self.app.root
            extra = self.app.get_edit_extra_height()
            self._grip_start = {
                "x": event.x_root,
                "y": event.y_root,
                "w": self.app.w,
                "wx": root.winfo_x(),
                "wy": root.winfo_y(),
                "extra": extra,
                "min_w": self._min_window_width(),
                "max_w": self._max_window_width(extra),
            }
        except Exception:
            self._grip_start = None

    def _on_grip_motion(self, event):
        start = self._grip_start
        if start is None or self.app.dialog_open:
            return
        dx = event.x_root - start["x"]
        dy = event.y_root - start["y"]
        delta = dx if abs(dx) >= abs(dy) else dy
        new_w = max(start["min_w"], min(start["max_w"], start["w"] + delta))
        new_h = new_w + start["extra"]
        if new_w == self.app.w and new_h == self.app.h:
            return
        self.app.w = new_w
        self.app.h = new_h
        try:
            self.app.root.geometry(
                f"{new_w}x{new_h}+{start['wx']}+{start['wy']}")
        except Exception:
            return
        if getattr(self.app, "active_view", "") == "maps":
            self.app._on_canvas_resize()

    def _on_grip_release(self, event):
        if self._grip_start is None:
            return
        self._grip_start = None
        try:
            if getattr(self.app, "active_view", "") == "maps":
                self.app._do_canvas_redraw()
            elif not getattr(self.app, "active_view", ""):
                self.app.map_renderer.show_main_splash()
                if hasattr(self.app, '_sync_po_pos'):
                    self.app._sync_po_pos()
        except Exception as e:
            print(f"[WINDOW] Resize redraw error: {e}")
        self.app.save_settings()

    def resize_up_hotkey(self):
        """Ctrl+Up - proportional grow, top-left corner stays fixed."""
        if self.app.dialog_open:
            return
        self.apply_anchor_resize(20)

    def resize_down_hotkey(self):
        """Ctrl+Down - proportional shrink, top-left corner stays fixed."""
        if self.app.dialog_open:
            return
        self.apply_anchor_resize(-20)

    def apply_anchor_resize(self, delta):
        old_w = self.app.w
        min_w = self._min_window_width()
        max_w = int(getattr(self.app, "max_window_w", 1000))
        new_w = max(min_w, min(max_w, old_w + delta))
        if new_w == old_w:
            return
        self.app.w = new_w
        self.app.h = new_w + self.app.get_edit_extra_height()
        root = self.app.root
        root.geometry(
            f"{self.app.w}x{self.app.h}+{root.winfo_x()}+{root.winfo_y()}")
        if getattr(self.app, "active_view", "") == "maps":
            self.app._on_canvas_resize()
        self.app.save_settings()

    def toggle_visibility(self):
        if self.app.dialog_open: return 
        if self.app.root.winfo_viewable(): 
            self.app.root.withdraw()
        else: 
            self.app.root.deiconify()

    def focus_game_window(self):
        """Повертає фокус у вікно гри World of Tanks."""
        try:
            user32 = ctypes.windll.user32
            game_hwnd = user32.FindWindowW(None, "World of Tanks")
            if not game_hwnd:
                candidates = []

                @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
                def enum_proc(hwnd, _):
                    if not user32.IsWindowVisible(hwnd):
                        return True
                    length = user32.GetWindowTextLengthW(hwnd)
                    if length <= 0:
                        return True
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    title = (buf.value or "").lower()
                    if "world of tanks" in title or "wot" in title:
                        candidates.append(hwnd)
                    return True

                user32.EnumWindows(enum_proc, 0)
                if candidates:
                    game_hwnd = candidates[0]
            if not game_hwnd:
                return False
            user32.ShowWindow(game_hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(game_hwnd)
            return True
        except Exception:
            return False

    def dock_tomato_window(self, attempt=0):
        app = self.app
        if not hasattr(app, 'tomato') or not app.tomato or not app.tomato.proc: 
            return
        
        if not app.tomato.proc.is_alive():
            return

        hwnd = ctypes.windll.user32.FindWindowW(None, "WoT_Tomato_Hidden_Window")
        
        if hwnd:
            frame_hwnd = app.browser_frame.winfo_id()
            ctypes.windll.user32.SetParent(hwnd, frame_hwnd)
            style = _get_window_long(hwnd, GWL_STYLE)
            style &= ~(WS_POPUP | WS_CAPTION | WS_SYSMENU | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX)
            style |= (WS_CHILD | WS_CLIPSIBLINGS)
            _set_window_long(hwnd, GWL_STYLE, style)

            exstyle = _get_window_long(hwnd, GWL_EXSTYLE)
            exstyle &= ~(WS_EX_APPWINDOW | WS_EX_WINDOWEDGE | WS_EX_CLIENTEDGE | WS_EX_DLGMODALFRAME)
            _set_window_long(hwnd, GWL_EXSTYLE, exstyle)

            app.tomato_hwnd = hwnd
            self._last_tomato_size = None
            self.resize_tomato_window()
            SetWindowPos(hwnd, None, 0, 0, app.browser_frame.winfo_width(), app.browser_frame.winfo_height(), SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)
            app.root.after(700, self.tomato_watcher)
        else:
            if attempt > 100:
                return
                
            app.root.after(100, lambda: self.dock_tomato_window(attempt + 1))

    def tomato_watcher(self):
        app = self.app
        if app.tomato_hwnd and app.btn_mode_stats.cget("bg") == "#d32f2f":
            self.resize_tomato_window()
            app.root.after(700, self.tomato_watcher)

    def resize_tomato_window(self, event=None):
        app = self.app
        if hasattr(app, 'tomato_hwnd') and app.tomato_hwnd:
            w = app.browser_frame.winfo_width()
            h = app.browser_frame.winfo_height()
            if w > 10 and h > 10:
                size = (w, h)
                if size != self._last_tomato_size:
                    ctypes.windll.user32.MoveWindow(app.tomato_hwnd, 0, 0, w, h, True)
                    self._last_tomato_size = size
