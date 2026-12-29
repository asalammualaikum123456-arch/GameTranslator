from __future__ import annotations

import tkinter as tk

from app.win_utils import enable_dpi_awareness


def main() -> None:
    enable_dpi_awareness()
    from app.ui_main import GameTranslateApp

    root = tk.Tk()
    GameTranslateApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
