from __future__ import annotations

import tkinter as tk
from typing import Callable

from app.win_utils import get_virtual_screen_rect


class RegionSnipper(tk.Toplevel):
    """Overlay layar penuh untuk memilih area dialog/subtitle game."""

    def __init__(
        self,
        master: tk.Misc,
        on_selected: Callable[[tuple[int, int, int, int]], None],
        on_cancel: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(master)
        self._on_selected = on_selected
        self._on_cancel = on_cancel
        self._v_left, self._v_top, self._v_width, self._v_height = get_virtual_screen_rect()
        self._start_x = 0
        self._start_y = 0
        self._rect_id: int | None = None
        self._label_id: int | None = None
        self._dragging = False

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.30)
        self.configure(bg="#090D16")
        self.geometry(f"{self._v_width}x{self._v_height}+{self._v_left}+{self._v_top}")

        self._canvas = tk.Canvas(
            self,
            bg="#090D16",
            highlightthickness=0,
            cursor="crosshair",
        )
        self._canvas.pack(fill="both", expand=True)

        banner_x = self._v_width // 2
        self._canvas.create_rectangle(
            banner_x - 270, 22, banner_x + 270, 62,
            fill="#0F172A",
            outline="#38BDF8",
            width=2,
        )
        self._canvas.create_text(
            banner_x,
            42,
            text="Tarik kotak di sekitar subtitle / dialog game  •  Tekan ESC untuk batal",
            fill="#F8FAFC",
            font=("Segoe UI", 11, "bold"),
        )

        self._canvas.bind("<ButtonPress-1>", self._on_press)
        self._canvas.bind("<B1-Motion>", self._on_motion)
        self._canvas.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Escape>", self._cancel)
        self.bind("<ButtonPress-3>", self._cancel)

        self.focus_force()
        self.grab_set()

    def _on_press(self, event: tk.Event[tk.Canvas]) -> None:
        self._start_x = event.x
        self._start_y = event.y
        self._dragging = True
        if self._rect_id is not None:
            self._canvas.delete(self._rect_id)
        if self._label_id is not None:
            self._canvas.delete(self._label_id)
        self._rect_id = self._canvas.create_rectangle(
            self._start_x,
            self._start_y,
            self._start_x,
            self._start_y,
            outline="#38BDF8",
            width=3,
            fill="#1E293B",
            stipple="gray25",
        )
        self._label_id = self._canvas.create_text(
            self._start_x + 8,
            max(16, self._start_y - 14),
            text="0 x 0 px",
            fill="#38BDF8",
            font=("Segoe UI", 10, "bold"),
            anchor="sw",
        )

    def _on_motion(self, event: tk.Event[tk.Canvas]) -> None:
        if not self._dragging or self._rect_id is None:
            return
        self._canvas.coords(self._rect_id, self._start_x, self._start_y, event.x, event.y)
        w = abs(event.x - self._start_x)
        h = abs(event.y - self._start_y)
        if self._label_id is not None:
            tx = min(self._start_x, event.x)
            ty = max(24, min(self._start_y, event.y) - 8)
            self._canvas.coords(self._label_id, tx, ty)
            self._canvas.itemconfigure(self._label_id, text=f"{w} x {h} px")

    def _on_release(self, event: tk.Event[tk.Canvas]) -> None:
        if not self._dragging:
            return
        self._dragging = False
        x1 = min(self._start_x, event.x)
        y1 = min(self._start_y, event.y)
        x2 = max(self._start_x, event.x)
        y2 = max(self._start_y, event.y)
        w = x2 - x1
        h = y2 - y1

        self._cleanup()
        if w < 15 or h < 12:
            if self._on_cancel:
                self._on_cancel()
            return
        abs_x = self._v_left + x1
        abs_y = self._v_top + y1
        self._on_selected((abs_x, abs_y, w, h))

    def _cancel(self, _event: tk.Event[tk.Misc] | None = None) -> None:
        self._cleanup()
        if self._on_cancel:
            self._on_cancel()

    def _cleanup(self) -> None:
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()
