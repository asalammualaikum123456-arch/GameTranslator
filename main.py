from __future__ import annotations

import tkinter as tk
import traceback
from tkinter import messagebox

from app.win_utils import enable_dpi_awareness


def main() -> None:
    try:
        enable_dpi_awareness()
        from app.ui_main import GameTranslateApp

        root = tk.Tk()
        GameTranslateApp(root)
        root.mainloop()
    except Exception:
        error = traceback.format_exc()
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "GameTranslator gagal dijalankan",
            "Aplikasi tidak dapat dimulai.\n\n"
            "Pesan teknis:\n"
            f"{error[-4000:]}\n\n"
            "Jika masalah berlanjut, hapus folder:\n"
            "%LOCALAPPDATA%\\GameTranslator",
        )
        root.destroy()


if __name__ == "__main__":
    main()
