from __future__ import annotations

import tkinter as tk
from typing import Any, Callable

from app.win_utils import (
    get_virtual_screen_rect,
    set_window_click_through,
    set_window_exclude_from_capture,
    set_window_topmost,
)


class SubtitleOverlay(tk.Toplevel):
    """Jendela overlay mengambang untuk menampilkan terjemahan di atas game."""

    def __init__(
        self,
        master: tk.Misc,
        overlay_cfg: dict[str, Any],
        on_geometry_change: Callable[[int, int, int, int], None] | None = None,
        on_toggle_lock: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master)
        self._cfg = dict(overlay_cfg)
        self._on_geometry_change = on_geometry_change
        self._on_toggle_lock = on_toggle_lock
        self._drag_start: tuple[int, int, int, int] | None = None
        self._resize_start: tuple[int, int, int, int] | None = None
        self._topmost_job: str | None = None

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self._schedule_topmost_refresh()

        self._container = tk.Frame(self, bg="#0B1220", highlightthickness=1, highlightbackground="#38BDF8")
        self._container.pack(fill="both", expand=True)

        self._header = tk.Frame(self._container, bg="#131F35", height=24)
        self._header.pack(fill="x", side="top")
        self._header.pack_propagate(False)

        self._title_lbl = tk.Label(
            self._header,
            text="GameTranslateID  •  Geser untuk memindah",
            bg="#131F35",
            fg="#94A3B8",
            font=("Segoe UI", 8, "bold"),
            anchor="w",
            padx=8,
        )
        self._title_lbl.pack(side="left", fill="both", expand=True)

        self._lock_btn = tk.Label(
            self._header,
            text="🔓 Terbuka (F11)",
            bg="#1E293B",
            fg="#38BDF8",
            font=("Segoe UI", 8, "bold"),
            padx=8,
            cursor="hand2",
        )
        self._lock_btn.pack(side="right", padx=4, pady=2)
        self._lock_btn.bind("<Button-1>", lambda _e: self._on_toggle_lock() if self._on_toggle_lock else None)

        self._body = tk.Frame(self._container, bg="#0B1220", padx=14, pady=8)
        self._body.pack(fill="both", expand=True)

        self._orig_lbl = tk.Label(
            self._body,
            text="",
            bg="#0B1220",
            fg="#94A3B8",
            font=("Segoe UI", 10),
            justify="center",
            anchor="n",
            wraplength=800,
        )
        self._orig_lbl.pack(fill="x", pady=(0, 4))

        self._trans_lbl = tk.Label(
            self._body,
            text="Siap menerjemahkan game ke Bahasa Indonesia.\nTekan F10 untuk memilih area teks di layar game.",
            bg="#0B1220",
            fg="#F8FAFC",
            font=("Segoe UI", 16, "bold"),
            justify="center",
            anchor="n",
            wraplength=800,
        )
        self._trans_lbl.pack(fill="both", expand=True)

        self._resize_grip = tk.Label(
            self._container,
            text="◢",
            bg="#0B1220",
            fg="#475569",
            font=("Segoe UI", 9),
            cursor="size_nw_se",
        )
        self._resize_grip.place(relx=1.0, rely=1.0, anchor="se")

        for widget in (self._header, self._title_lbl, self._body, self._orig_lbl, self._trans_lbl):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)
            widget.bind("<ButtonRelease-1>", self._end_drag)

        self._resize_grip.bind("<ButtonPress-1>", self._start_resize)
        self._resize_grip.bind("<B1-Motion>", self._on_resize)
        self._resize_grip.bind("<ButtonRelease-1>", self._end_resize)

        self.apply_settings(self._cfg)

    def apply_settings(self, overlay_cfg: dict[str, Any]) -> None:
        self._cfg = dict(overlay_cfg)
        x = int(self._cfg.get("x", 220))
        y = int(self._cfg.get("y", 700))
        w = max(280, int(self._cfg.get("width", 860)))
        h = max(90, int(self._cfg.get("height", 155)))
        self.geometry(f"{w}x{h}+{x}+{y}")

        bg = str(self._cfg.get("bg_color", "#0B1220"))
        text_color = str(self._cfg.get("text_color", "#F8FAFC"))
        orig_color = str(self._cfg.get("orig_color", "#94A3B8"))
        font_size = max(10, min(36, int(self._cfg.get("font_size", 16))))
        opacity = max(0.25, min(1.0, float(self._cfg.get("opacity", 0.86))))
        click_through = bool(self._cfg.get("click_through", False))
        exclude_capture = bool(self._cfg.get("exclude_from_capture", True))
        show_orig = bool(self._cfg.get("show_original", True))

        self.attributes("-alpha", opacity)
        border_color = "#1E293B" if click_through else "#38BDF8"
        self._container.configure(bg=bg, highlightbackground=border_color)
        self._body.configure(bg=bg)
        self._resize_grip.configure(bg=bg)
        self._orig_lbl.configure(
            bg=bg,
            fg=orig_color,
            font=("Segoe UI", max(9, font_size - 5)),
            wraplength=max(200, w - 36),
        )
        self._trans_lbl.configure(
            bg=bg,
            fg=text_color,
            font=("Segoe UI", font_size, "bold"),
            wraplength=max(200, w - 36),
        )

        if show_orig:
            if not self._orig_lbl.winfo_ismapped():
                self._orig_lbl.pack(fill="x", pady=(0, 4), before=self._trans_lbl)
        else:
            self._orig_lbl.pack_forget()

        if click_through:
            self._header.pack_forget()
            self._title_lbl.configure(text="GameTranslateID  •  Terkunci (Tembus Klik)")
            self._lock_btn.configure(text="🔒 Terkunci (F11)", fg="#10B981")
            self._resize_grip.place_forget()
        else:
            self._header.pack(fill="x", side="top")
            self._header.pack_propagate(False)
            self._title_lbl.configure(text="GameTranslateID  •  Geser untuk memindah")
            self._lock_btn.configure(text="🔓 Terbuka (F11)", fg="#38BDF8")
            self._resize_grip.place(relx=1.0, rely=1.0, anchor="se")

        if self._cfg.get("visible", True):
            self.deiconify()
        else:
            self.withdraw()

        self.update_idletasks()
        hwnd = self.winfo_id()
        set_window_topmost(hwnd, True)
        set_window_click_through(hwnd, click_through)
        set_window_exclude_from_capture(hwnd, exclude_capture)

    def _schedule_topmost_refresh(self) -> None:
        if self._topmost_job is not None:
            self.after_cancel(self._topmost_job)
        self._topmost_job = self.after(500, self._refresh_topmost)

    def _refresh_topmost(self) -> None:
        if not self.winfo_exists():
            self._topmost_job = None
            return
        if self._cfg.get("visible", True):
            self.attributes("-topmost", True)
            set_window_topmost(self.winfo_id(), True)
        self._topmost_job = self.after(500, self._refresh_topmost)

    def set_translation(self, original: str, translated: str) -> None:
        self._cfg["visible"] = True
        self.deiconify()
        self.attributes("-topmost", True)
        set_window_topmost(self.winfo_id(), True)
        self._orig_lbl.configure(text=original.strip())
        self._trans_lbl.configure(text=translated.strip() or "—")

    def position_for_capture_region(self, region: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        region_x, region_y, region_w, region_h = region
        left, top, screen_w, screen_h = get_virtual_screen_rect()
        width = max(90, min(region_w, screen_w))
        height = max(45, min(region_h, screen_h))
        x = max(left, min(region_x, left + screen_w - width))
        y = max(top, min(region_y, top + screen_h - height))

        self.geometry(f"{width}x{height}+{x}+{y}")
        self.update_idletasks()
        if self._on_geometry_change:
            self._on_geometry_change(x, y, width, height)
        return x, y, width, height

    def activate_game_mode(self) -> None:
        self._header.pack_forget()
        self._orig_lbl.pack_forget()
        self._body.configure(padx=8, pady=6)
        self._trans_lbl.configure(
            justify="center",
            anchor="center",
        )
        self.deiconify()
        self.attributes("-topmost", True)
        set_window_topmost(self.winfo_id(), True)

    def set_status_message(self, message: str) -> None:
        self._orig_lbl.configure(text="")
        self._trans_lbl.configure(text=message)

    def _start_drag(self, event: tk.Event[tk.Misc]) -> None:
        if self._cfg.get("click_through"):
            return
        self._drag_start = (event.x_root, event.y_root, self.winfo_x(), self.winfo_y())

    def _on_drag(self, event: tk.Event[tk.Misc]) -> None:
        if not self._drag_start or self._cfg.get("click_through"):
            return
        sx, sy, wx, wy = self._drag_start
        nx = wx + (event.x_root - sx)
        ny = wy + (event.y_root - sy)
        self.geometry(f"+{nx}+{ny}")

    def _end_drag(self, _event: tk.Event[tk.Misc]) -> None:
        if self._drag_start and self._on_geometry_change:
            self._on_geometry_change(self.winfo_x(), self.winfo_y(), self.winfo_width(), self.winfo_height())
        self._drag_start = None

    def _start_resize(self, event: tk.Event[tk.Misc]) -> None:
        if self._cfg.get("click_through"):
            return
        self._resize_start = (event.x_root, event.y_root, self.winfo_width(), self.winfo_height())

    def _on_resize(self, event: tk.Event[tk.Misc]) -> None:
        if not self._resize_start or self._cfg.get("click_through"):
            return
        sx, sy, sw, sh = self._resize_start
        nw = max(280, sw + (event.x_root - sx))
        nh = max(90, sh + (event.y_root - sy))
        self.geometry(f"{nw}x{nh}")
        wrap = max(200, nw - 36)
        self._orig_lbl.configure(wraplength=wrap)
        self._trans_lbl.configure(wraplength=wrap)

    def _end_resize(self, _event: tk.Event[tk.Misc]) -> None:
        if self._resize_start and self._on_geometry_change:
            self._on_geometry_change(self.winfo_x(), self.winfo_y(), self.winfo_width(), self.winfo_height())
        self._resize_start = None
