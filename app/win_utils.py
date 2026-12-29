from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading
from typing import Callable

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

GWL_EXSTYLE = -20
HWND_TOPMOST = -1
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_VK_MAP: dict[str, int] = {
    **{f"F{i}": 0x6F + i for i in range(1, 25)},
    **{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
    **{str(d): ord(str(d)) for d in range(0, 10)},
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "PAUSE": 0x13,
    "`": 0xC0,
    "TILDE": 0xC0,
}


def enable_dpi_awareness() -> None:
    """Aktifkan Per-Monitor DPI Awareness agar koordinat tangkap layar akurat."""
    try:
        shcore = ctypes.windll.shcore
        # PROCESS_PER_MONITOR_DPI_AWARE = 2
        if shcore.SetProcessDpiAwareness(2) == 0:
            return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


def get_virtual_screen_rect() -> tuple[int, int, int, int]:
    """Mengembalikan (left, top, width, height) untuk seluruh monitor aktif."""
    left = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    top = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    width = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    height = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    if width <= 0 or height <= 0:
        width = user32.GetSystemMetrics(0)
        height = user32.GetSystemMetrics(1)
        left, top = 0, 0
    return left, top, width, height


def set_window_click_through(hwnd: int, enabled: bool) -> bool:
    """Aktifkan atau nonaktifkan mode tembus klik (click-through) pada jendela."""
    try:
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if enabled:
            new_style = style | WS_EX_LAYERED | WS_EX_TRANSPARENT
        else:
            new_style = (style | WS_EX_LAYERED) & ~WS_EX_TRANSPARENT
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
        return True
    except Exception:
        return False


def set_window_topmost(hwnd: int, enabled: bool = True) -> bool:
    """Pastikan jendela tetap berada di lapisan atas Windows."""
    try:
        hwnd_insert_after = HWND_TOPMOST if enabled else -2
        return bool(user32.SetWindowPos(
            hwnd,
            hwnd_insert_after,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        ))
    except Exception:
        return False


def set_window_exclude_from_capture(hwnd: int, enabled: bool) -> bool:
    """Sembunyikan overlay dari tangkapan layar OCR agar tidak terjadi loop."""
    try:
        affinity = WDA_EXCLUDEFROMCAPTURE if enabled else WDA_NONE
        return bool(user32.SetWindowDisplayAffinity(hwnd, affinity))
    except Exception:
        return False


def parse_hotkey(hotkey_str: str) -> tuple[int, int] | None:
    """Ubah string hotkey seperti 'F8' atau 'Ctrl+Shift+T' menjadi (modifiers, vk)."""
    if not hotkey_str or not hotkey_str.strip():
        return None
    parts = [p.strip().upper() for p in hotkey_str.split("+") if p.strip()]
    if not parts:
        return None

    mods = MOD_NOREPEAT
    vk = None
    for part in parts:
        if part in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif part == "ALT":
            mods |= MOD_ALT
        elif part == "SHIFT":
            mods |= MOD_SHIFT
        elif part in ("WIN", "SUPER"):
            mods |= MOD_WIN
        else:
            vk = _VK_MAP.get(part)
    if vk is None:
        return None
    return mods, vk


class GlobalHotkeyManager:
    """Pengelola global hotkey Windows berbasis RegisterHotKey di background thread."""

    def __init__(self, on_hotkey: Callable[[str], None]) -> None:
        self._on_hotkey = on_hotkey
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._bindings: dict[str, str] = {}
        self._id_to_action: dict[int, str] = {}
        self.failed_hotkeys: list[str] = []

    def start(self, bindings: dict[str, str]) -> None:
        self.stop()
        with self._lock:
            self._bindings = dict(bindings)
            self.failed_hotkeys = []
        self._ready.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="HotkeyThread")
        self._thread.start()
        self._ready.wait(timeout=2.0)

    def stop(self) -> None:
        with self._lock:
            tid = self._thread_id
        if tid is not None:
            user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
        self._thread_id = None

    def _run_loop(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()
        self._id_to_action.clear()
        failed: list[str] = []

        hotkey_id = 1
        for action, key_str in self._bindings.items():
            parsed = parse_hotkey(key_str)
            if not parsed:
                failed.append(f"{action} ({key_str})")
                continue
            mods, vk = parsed
            ok = user32.RegisterHotKey(None, hotkey_id, mods, vk)
            if ok:
                self._id_to_action[hotkey_id] = action
                hotkey_id += 1
            else:
                failed.append(f"{action} ({key_str})")

        with self._lock:
            self.failed_hotkeys = failed
        self._ready.set()

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                action = self._id_to_action.get(int(msg.wParam))
                if action:
                    try:
                        self._on_hotkey(action)
                    except Exception:
                        pass

        for hid in list(self._id_to_action):
            user32.UnregisterHotKey(None, hid)
        self._id_to_action.clear()
