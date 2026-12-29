from __future__ import annotations

from datetime import datetime
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any
import webbrowser

from PIL import Image, ImageTk

from app import __version__
from app.capture import capture_region, compute_frame_diff, preprocess_image
from app.config import (
    SUPPORTED_SOURCE_LANGUAGES,
    load_config,
    load_glossary,
    load_profiles,
    save_config,
    save_glossary,
    save_profiles,
)
from app.ocr_engine import (
    WindowsOcrWorker,
    find_tesseract_binary,
    recognize_and_translate_vision_ai,
    recognize_with_tesseract,
)
from app.translator import clear_translation_cache, translate_text
from app.ui_overlay import SubtitleOverlay
from app.ui_snipper import RegionSnipper
from app.win_utils import GlobalHotkeyManager

PALETTE = {
    "bg": "#0F172A",
    "surface": "#1E293B",
    "surface_alt": "#162032",
    "border": "#334155",
    "text": "#F8FAFC",
    "muted": "#94A3B8",
    "accent": "#38BDF8",
    "accent_dark": "#0284C7",
    "success": "#10B981",
    "warning": "#F59E0B",
    "danger": "#EF4444",
}

PREPROCESS_OPTIONS: list[tuple[str, str]] = [
    ("auto", "Otomatis (Umum)"),
    ("light_on_dark", "Teks Terang / Latar Gelap"),
    ("dark_on_light", "Teks Gelap / Latar Terang"),
    ("upscale_2x", "Perbesar 2x (Font Kecil)"),
    ("none", "Tanpa Proses (Asli)"),
]

OCR_OPTIONS: list[tuple[str, str]] = [
    ("windows_ocr", "Windows OCR (Bawaan & Gratis)"),
    ("tesseract", "Tesseract OCR (Lokal Opsional)"),
    ("vision_ai", "Vision AI (Gemini / OpenAI)"),
]

TRANSLATOR_OPTIONS: list[tuple[str, str]] = [
    ("google", "Google Translate (Gratis, Cepat)"),
    ("mymemory", "MyMemory (Gratis Cadangan)"),
    ("libretranslate", "LibreTranslate (Kustom URL)"),
    ("gemini", "Gemini AI (Kualitas RPG/Kontekstual)"),
    ("openai_compat", "OpenAI / LLM Kompatibel"),
]


class GameTranslateApp:
    """Aplikasi GUI desktop penerjemah game ke Bahasa Indonesia."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.cfg = load_config()
        self.profiles = load_profiles()
        self.glossary = load_glossary()

        self.ocr_worker = WindowsOcrWorker()
        self.hotkey_mgr = GlobalHotkeyManager(self._on_global_hotkey)
        self.ui_queue: queue.Queue[tuple[str, Any]] = queue.Queue()

        self.auto_running = False
        self._busy = False
        self._auto_job_id: str | None = None
        self._last_frame: Image.Image | None = None
        self._last_ocr_text = ""
        self._last_clipboard_text = ""
        self._preview_photo: ImageTk.PhotoImage | None = None
        self._history: list[dict[str, str]] = []
        self._snipper: RegionSnipper | None = None

        self._configure_root()
        self._setup_styles()
        self._init_variables()
        self._build_ui()

        self.overlay = SubtitleOverlay(
            self.root,
            self.cfg["overlay"],
            on_geometry_change=self._on_overlay_geometry_changed,
            on_toggle_lock=self.toggle_overlay_lock,
        )

        self._refresh_region_label()
        self._refresh_glossary_tree()
        self._refresh_profiles_combo()
        self._detect_ocr_languages_async()
        self._register_hotkeys()

        self.root.after(100, self._process_ui_queue)
        self.root.after(800, self._poll_clipboard)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _configure_root(self) -> None:
        self.root.title(f"GameTranslateID v{__version__} — Penerjemah Game Bahasa Indonesia")
        self.root.geometry("940x680")
        self.root.minsize(820, 600)
        self.root.configure(bg=PALETTE["bg"])

    def _setup_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=PALETTE["bg"], foreground=PALETTE["text"], font=("Segoe UI", 10))
        style.configure("TFrame", background=PALETTE["bg"])
        style.configure("Card.TFrame", background=PALETTE["surface"], relief="flat")
        style.configure("TLabel", background=PALETTE["bg"], foreground=PALETTE["text"])
        style.configure("Card.TLabel", background=PALETTE["surface"], foreground=PALETTE["text"])
        style.configure("Muted.TLabel", background=PALETTE["bg"], foreground=PALETTE["muted"], font=("Segoe UI", 9))
        style.configure("CardMuted.TLabel", background=PALETTE["surface"], foreground=PALETTE["muted"], font=("Segoe UI", 9))
        style.configure("Title.TLabel", background=PALETTE["bg"], foreground=PALETTE["text"], font=("Segoe UI", 15, "bold"))
        style.configure("Section.TLabel", background=PALETTE["surface"], foreground=PALETTE["accent"], font=("Segoe UI", 10, "bold"))

        style.configure("TNotebook", background=PALETTE["bg"], borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background=PALETTE["surface"],
            foreground=PALETTE["muted"],
            padding=(14, 8),
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", PALETTE["accent_dark"])],
            foreground=[("selected", PALETTE["text"])],
        )

        style.configure(
            "TButton",
            background=PALETTE["surface"],
            foreground=PALETTE["text"],
            borderwidth=1,
            focusthickness=0,
            padding=(12, 7),
        )
        style.map("TButton", background=[("active", PALETTE["border"])])

        style.configure(
            "Accent.TButton",
            background=PALETTE["accent_dark"],
            foreground="#FFFFFF",
            font=("Segoe UI", 10, "bold"),
            padding=(14, 8),
        )
        style.map("Accent.TButton", background=[("active", PALETTE["accent"])])

        style.configure(
            "Success.TButton",
            background="#059669",
            foreground="#FFFFFF",
            font=("Segoe UI", 10, "bold"),
            padding=(14, 8),
        )
        style.map("Success.TButton", background=[("active", PALETTE["success"])])

        style.configure(
            "TCombobox",
            fieldbackground=PALETTE["surface_alt"],
            background=PALETTE["surface"],
            foreground=PALETTE["text"],
            arrowcolor=PALETTE["accent"],
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", PALETTE["surface_alt"])],
            foreground=[("readonly", PALETTE["text"])],
        )
        style.configure(
            "TEntry",
            fieldbackground=PALETTE["surface_alt"],
            foreground=PALETTE["text"],
            insertcolor=PALETTE["text"],
        )
        style.configure(
            "TCheckbutton",
            background=PALETTE["surface"],
            foreground=PALETTE["text"],
        )
        style.configure(
            "Treeview",
            background=PALETTE["surface_alt"],
            fieldbackground=PALETTE["surface_alt"],
            foreground=PALETTE["text"],
            rowheight=26,
            borderwidth=0,
        )
        style.configure(
            "Treeview.Heading",
            background=PALETTE["surface"],
            foreground=PALETTE["accent"],
            font=("Segoe UI", 9, "bold"),
        )

    def _init_variables(self) -> None:
        self.var_source_lang = tk.StringVar(value=self._label_for_code(SUPPORTED_SOURCE_LANGUAGES, self.cfg["source_lang"]))
        self.var_ocr_engine = tk.StringVar(value=self._label_for_code(OCR_OPTIONS, self.cfg["ocr_engine"]))
        self.var_trans_engine = tk.StringVar(value=self._label_for_code(TRANSLATOR_OPTIONS, self.cfg["translator_engine"]))
        self.var_preprocess = tk.StringVar(value=self._label_for_code(PREPROCESS_OPTIONS, self.cfg["preprocess_mode"]))
        self.var_clipboard_watch = tk.BooleanVar(value=bool(self.cfg.get("clipboard_watch", False)))
        self.var_merge_lines = tk.BooleanVar(value=bool(self.cfg.get("merge_lines", True)))

        ov = self.cfg["overlay"]
        self.var_ov_visible = tk.BooleanVar(value=bool(ov.get("visible", True)))
        self.var_ov_lock = tk.BooleanVar(value=bool(ov.get("click_through", False)))
        self.var_ov_exclude = tk.BooleanVar(value=bool(ov.get("exclude_from_capture", True)))
        self.var_ov_show_orig = tk.BooleanVar(value=bool(ov.get("show_original", True)))
        self.var_ov_font = tk.IntVar(value=int(ov.get("font_size", 16)))
        self.var_ov_opacity = tk.DoubleVar(value=float(ov.get("opacity", 0.86)))
        self.var_ov_text_color = tk.StringVar(value=str(ov.get("text_color", "#F8FAFC")))
        self.var_auto_interval = tk.IntVar(value=int(self.cfg.get("auto_interval_ms", 900)))
        self.var_diff_thresh = tk.DoubleVar(value=float(self.cfg.get("diff_threshold", 3.5)))

        api = self.cfg["api"]
        self.var_gemini_key = tk.StringVar(value=api.get("gemini_key", ""))
        self.var_gemini_model = tk.StringVar(value=api.get("gemini_model", "gemini-2.5-flash"))
        self.var_openai_url = tk.StringVar(value=api.get("openai_base_url", "https://api.openai.com/v1"))
        self.var_openai_key = tk.StringVar(value=api.get("openai_key", ""))
        self.var_openai_model = tk.StringVar(value=api.get("openai_model", "gpt-4o-mini"))
        self.var_libre_url = tk.StringVar(value=api.get("libretranslate_url", "https://libretranslate.com/translate"))
        self.var_libre_key = tk.StringVar(value=api.get("libretranslate_key", ""))
        self.var_tess_path = tk.StringVar(value=api.get("tesseract_path", ""))

        hk = self.cfg["hotkeys"]
        self.var_hk_capture = tk.StringVar(value=hk.get("capture", "F8"))
        self.var_hk_auto = tk.StringVar(value=hk.get("auto_toggle", "F9"))
        self.var_hk_select = tk.StringVar(value=hk.get("select_region", "F10"))
        self.var_hk_lock = tk.StringVar(value=hk.get("overlay_lock", "F11"))

        self.var_profile_name = tk.StringVar(value="")
        self.var_status = tk.StringVar(value="Siap. Tekan F10 untuk memilih area teks di layar game.")

    @staticmethod
    def _label_for_code(options: list[tuple[str, str]], code: str) -> str:
        for c, label in options:
            if c == code:
                return label
        return options[0][1]

    @staticmethod
    def _code_for_label(options: list[tuple[str, str]], label: str) -> str:
        for c, lbl in options:
            if lbl == label:
                return c
        return options[0][0]

    def _build_ui(self) -> None:
        header = ttk.Frame(self.root, padding=(16, 12, 16, 6))
        header.pack(fill="x")

        title_box = ttk.Frame(header)
        title_box.pack(side="left", fill="x", expand=True)
        ttk.Label(title_box, text="GameTranslateID", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            title_box,
            text="Penerjemah Layar Game Real-Time ke Bahasa Indonesia  •  Tip: Gunakan mode Borderless / Windowed Fullscreen pada game",
            style="Muted.TLabel",
        ).pack(anchor="w")

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=14, pady=(4, 8))

        self.tab_main = ttk.Frame(self.notebook, padding=10)
        self.tab_settings = ttk.Frame(self.notebook, padding=10)
        self.tab_profiles = ttk.Frame(self.notebook, padding=10)
        self.tab_history = ttk.Frame(self.notebook, padding=10)

        self.notebook.add(self.tab_main, text="  Utama & Live  ")
        self.notebook.add(self.tab_settings, text="  Pengaturan Mesin & Overlay  ")
        self.notebook.add(self.tab_profiles, text="  Profil Game & Kamus  ")
        self.notebook.add(self.tab_history, text="  Riwayat  ")

        self._build_main_tab()
        self._build_settings_tab()
        self._build_profiles_tab()
        self._build_history_tab()

        status_bar = ttk.Frame(self.root, padding=(16, 4, 16, 10))
        status_bar.pack(fill="x", side="bottom")
        ttk.Label(status_bar, textvariable=self.var_status, style="Muted.TLabel").pack(side="left")

    def _build_main_tab(self) -> None:
        # Baris tombol aksi utama
        ctrl_card = ttk.Frame(self.tab_main, style="Card.TFrame", padding=12)
        ctrl_card.pack(fill="x", pady=(0, 10))

        btn_row = ttk.Frame(ctrl_card, style="Card.TFrame")
        btn_row.pack(fill="x")

        ttk.Button(btn_row, text="🎯 Pilih Area (F10)", style="Accent.TButton", command=self.start_region_selection).pack(side="left", padx=(0, 8))
        ttk.Button(btn_row, text="⚡ Translate Sekali (F8)", command=self.trigger_single_capture).pack(side="left", padx=(0, 8))
        self.btn_auto = ttk.Button(btn_row, text="▶ Auto-Translate (F9): MATI", command=self.toggle_auto_watch)
        self.btn_auto.pack(side="left", padx=(0, 8))
        self.btn_lock = ttk.Button(btn_row, text="🔓 Kunci Overlay (F11)", command=self.toggle_overlay_lock)
        self.btn_lock.pack(side="left", padx=(0, 8))
        ttk.Button(btn_row, text="👁 Overlay", command=self.toggle_overlay_visibility).pack(side="left")

        info_row = ttk.Frame(ctrl_card, style="Card.TFrame")
        info_row.pack(fill="x", pady=(10, 0))

        self.lbl_region = ttk.Label(info_row, text="Area tangkapan: Belum dipilih", style="CardMuted.TLabel")
        self.lbl_region.pack(side="left")

        # Baris pilihan cepat
        quick_card = ttk.Frame(self.tab_main, style="Card.TFrame", padding=12)
        quick_card.pack(fill="x", pady=(0, 10))

        grid = ttk.Frame(quick_card, style="Card.TFrame")
        grid.pack(fill="x")

        ttk.Label(grid, text="Bahasa Game:", style="Card.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 6))
        cb_lang = ttk.Combobox(
            grid,
            textvariable=self.var_source_lang,
            values=[lbl for _, lbl in SUPPORTED_SOURCE_LANGUAGES],
            state="readonly",
            width=26,
        )
        cb_lang.grid(row=0, column=1, sticky="w", padx=(0, 16))
        cb_lang.bind("<<ComboboxSelected>>", lambda _e: self._sync_quick_settings())

        ttk.Label(grid, text="Terjemahan:", style="Card.TLabel").grid(row=0, column=2, sticky="w", padx=(0, 6))
        cb_tr = ttk.Combobox(
            grid,
            textvariable=self.var_trans_engine,
            values=[lbl for _, lbl in TRANSLATOR_OPTIONS],
            state="readonly",
            width=28,
        )
        cb_tr.grid(row=0, column=3, sticky="w", padx=(0, 16))
        cb_tr.bind("<<ComboboxSelected>>", lambda _e: self._sync_quick_settings())

        ttk.Label(grid, text="Filter Teks:", style="Card.TLabel").grid(row=1, column=0, sticky="w", padx=(0, 6), pady=(8, 0))
        cb_prep = ttk.Combobox(
            grid,
            textvariable=self.var_preprocess,
            values=[lbl for _, lbl in PREPROCESS_OPTIONS],
            state="readonly",
            width=26,
        )
        cb_prep.grid(row=1, column=1, sticky="w", padx=(0, 16), pady=(8, 0))
        cb_prep.bind("<<ComboboxSelected>>", lambda _e: self._sync_quick_settings())

        ttk.Checkbutton(
            grid,
            text="Auto-Translate Clipboard (otomatis terjemahkan teks yang di-copy)",
            variable=self.var_clipboard_watch,
            command=self._sync_quick_settings,
        ).grid(row=1, column=2, columnspan=2, sticky="w", pady=(8, 0))

        # Split Preview + Teks Asli & Hasil Indonesia
        split = ttk.Frame(self.tab_main)
        split.pack(fill="both", expand=True)
        split.columnconfigure(0, weight=2)
        split.columnconfigure(1, weight=3)
        split.rowconfigure(0, weight=1)

        left_card = ttk.Frame(split, style="Card.TFrame", padding=10)
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        ttk.Label(left_card, text="Pratinjau Area Tangkapan", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
        self.lbl_preview_img = tk.Label(
            left_card,
            text="Belum ada tangkapan layar.\nTekan F10 untuk memilih area dialog game.",
            bg="#090F1D",
            fg=PALETTE["muted"],
            font=("Segoe UI", 9),
            justify="center",
        )
        self.lbl_preview_img.pack(fill="both", expand=True)

        right_card = ttk.Frame(split, style="Card.TFrame", padding=10)
        right_card.grid(row=0, column=1, sticky="nsew")

        orig_hdr = ttk.Frame(right_card, style="Card.TFrame")
        orig_hdr.pack(fill="x")
        ttk.Label(orig_hdr, text="Teks Asli (OCR / Ketik Manual)", style="Section.TLabel").pack(side="left")
        ttk.Button(orig_hdr, text="Terjemahkan Teks Ini", command=self.translate_manual_text).pack(side="right")

        self.txt_original = tk.Text(
            right_card,
            height=5,
            wrap="word",
            bg=PALETTE["surface_alt"],
            fg=PALETTE["text"],
            insertbackground=PALETTE["text"],
            relief="flat",
            font=("Segoe UI", 10),
            padx=8,
            pady=6,
        )
        self.txt_original.pack(fill="both", expand=True, pady=(6, 10))

        tr_hdr = ttk.Frame(right_card, style="Card.TFrame")
        tr_hdr.pack(fill="x")
        ttk.Label(tr_hdr, text="Hasil Terjemahan (Bahasa Indonesia)", style="Section.TLabel").pack(side="left")
        ttk.Button(tr_hdr, text="Salin Hasil", command=self.copy_current_translation).pack(side="right")

        self.txt_translated = tk.Text(
            right_card,
            height=6,
            wrap="word",
            bg=PALETTE["surface_alt"],
            fg="#E2E8F0",
            insertbackground=PALETTE["text"],
            relief="flat",
            font=("Segoe UI", 11, "bold"),
            padx=8,
            pady=6,
        )
        self.txt_translated.pack(fill="both", expand=True, pady=(6, 0))

    def _build_settings_tab(self) -> None:
        canvas = tk.Canvas(self.tab_settings, bg=PALETTE["bg"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(self.tab_settings, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas, padding=(2, 2, 10, 10))
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas_window = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(canvas_window, width=e.width - 16))
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Bagian 1: OCR
        ocr_card = ttk.Frame(inner, style="Card.TFrame", padding=12)
        ocr_card.pack(fill="x", pady=(0, 10))
        ttk.Label(ocr_card, text="Mesin Pembaca Teks Layar (OCR)", style="Section.TLabel").pack(anchor="w", pady=(0, 8))

        row_ocr = ttk.Frame(ocr_card, style="Card.TFrame")
        row_ocr.pack(fill="x")
        ttk.Label(row_ocr, text="Engine OCR:", style="Card.TLabel").pack(side="left", padx=(0, 8))
        ttk.Combobox(
            row_ocr,
            textvariable=self.var_ocr_engine,
            values=[lbl for _, lbl in OCR_OPTIONS],
            state="readonly",
            width=34,
        ).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(
            row_ocr,
            text="Gabungkan baris dialog yang terpotong",
            variable=self.var_merge_lines,
        ).pack(side="left")

        self.lbl_win_ocr_langs = ttk.Label(
            ocr_card,
            text="Bahasa Windows OCR terpasang: memeriksa...",
            style="CardMuted.TLabel",
            wraplength=780,
        )
        self.lbl_win_ocr_langs.pack(anchor="w", pady=(8, 4))

        lang_help_row = ttk.Frame(ocr_card, style="Card.TFrame")
        lang_help_row.pack(fill="x")
        ttk.Button(
            lang_help_row,
            text="Buka Pengaturan Bahasa Windows (Tambah JP / CN / KR)",
            command=lambda: webbrowser.open("ms-settings:regionlanguage"),
        ).pack(side="left", padx=(0, 8))
        ttk.Label(
            lang_help_row,
            text="Tips: Jika game berbahasa Jepang/Mandarin/Korea belum terpasang di Windows, bisa pakai Vision AI.",
            style="CardMuted.TLabel",
        ).pack(side="left")

        tess_row = ttk.Frame(ocr_card, style="Card.TFrame")
        tess_row.pack(fill="x", pady=(8, 0))
        ttk.Label(tess_row, text="Path tesseract.exe (opsional):", style="Card.TLabel").pack(side="left", padx=(0, 8))
        ttk.Entry(tess_row, textvariable=self.var_tess_path, width=48).pack(side="left", padx=(0, 8))
        ttk.Button(tess_row, text="Cari...", command=self._browse_tesseract).pack(side="left")

        # Bagian 2: API Keys (Opsional)
        api_card = ttk.Frame(inner, style="Card.TFrame", padding=12)
        api_card.pack(fill="x", pady=(0, 10))
        ttk.Label(api_card, text="API Opsional (Untuk Terjemahan AI / Vision AI)", style="Section.TLabel").pack(anchor="w", pady=(0, 8))

        api_grid = ttk.Frame(api_card, style="Card.TFrame")
        api_grid.pack(fill="x")
        ttk.Label(api_grid, text="Gemini API Key:", style="Card.TLabel").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Entry(api_grid, textvariable=self.var_gemini_key, show="*", width=40).grid(row=0, column=1, sticky="w", padx=8, pady=3)
        ttk.Label(api_grid, text="Model:", style="Card.TLabel").grid(row=0, column=2, sticky="w", pady=3)
        ttk.Entry(api_grid, textvariable=self.var_gemini_model, width=22).grid(row=0, column=3, sticky="w", padx=8, pady=3)

        ttk.Label(api_grid, text="OpenAI Key:", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Entry(api_grid, textvariable=self.var_openai_key, show="*", width=40).grid(row=1, column=1, sticky="w", padx=8, pady=3)
        ttk.Label(api_grid, text="Model:", style="Card.TLabel").grid(row=1, column=2, sticky="w", pady=3)
        ttk.Entry(api_grid, textvariable=self.var_openai_model, width=22).grid(row=1, column=3, sticky="w", padx=8, pady=3)

        ttk.Label(api_grid, text="OpenAI Base URL:", style="Card.TLabel").grid(row=2, column=0, sticky="w", pady=3)
        ttk.Entry(api_grid, textvariable=self.var_openai_url, width=40).grid(row=2, column=1, columnspan=3, sticky="we", padx=8, pady=3)

        ttk.Label(api_grid, text="LibreTranslate URL:", style="Card.TLabel").grid(row=3, column=0, sticky="w", pady=3)
        ttk.Entry(api_grid, textvariable=self.var_libre_url, width=40).grid(row=3, column=1, sticky="w", padx=8, pady=3)
        ttk.Label(api_grid, text="API Key:", style="Card.TLabel").grid(row=3, column=2, sticky="w", pady=3)
        ttk.Entry(api_grid, textvariable=self.var_libre_key, show="*", width=22).grid(row=3, column=3, sticky="w", padx=8, pady=3)

        # Bagian 3: Overlay & Auto-Watch
        ov_card = ttk.Frame(inner, style="Card.TFrame", padding=12)
        ov_card.pack(fill="x", pady=(0, 10))
        ttk.Label(ov_card, text="Tampilan Overlay & Auto-Translate", style="Section.TLabel").pack(anchor="w", pady=(0, 8))

        ov_grid = ttk.Frame(ov_card, style="Card.TFrame")
        ov_grid.pack(fill="x")
        ttk.Label(ov_grid, text="Ukuran Font Overlay:", style="Card.TLabel").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Spinbox(ov_grid, from_=10, to=36, textvariable=self.var_ov_font, width=8).grid(row=0, column=1, sticky="w", padx=8, pady=3)

        ttk.Label(ov_grid, text="Transparansi (0.3 - 1.0):", style="Card.TLabel").grid(row=0, column=2, sticky="w", pady=3)
        tk.Scale(
            ov_grid,
            from_=0.30,
            to=1.0,
            resolution=0.05,
            orient="horizontal",
            variable=self.var_ov_opacity,
            bg=PALETTE["surface"],
            fg=PALETTE["text"],
            highlightthickness=0,
            length=160,
        ).grid(row=0, column=3, sticky="w", padx=8, pady=3)

        ttk.Label(ov_grid, text="Interval Auto-Watch (ms):", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Spinbox(ov_grid, from_=350, to=5000, increment=100, textvariable=self.var_auto_interval, width=8).grid(row=1, column=1, sticky="w", padx=8, pady=3)

        ttk.Label(ov_grid, text="Sensitivitas Perubahan:", style="Card.TLabel").grid(row=1, column=2, sticky="w", pady=3)
        ttk.Spinbox(ov_grid, from_=1.0, to=25.0, increment=0.5, textvariable=self.var_diff_thresh, width=8).grid(row=1, column=3, sticky="w", padx=8, pady=3)

        ttk.Checkbutton(ov_card, text="Tampilkan teks asli di atas terjemahan overlay", variable=self.var_ov_show_orig).pack(anchor="w", pady=(6, 0))
        ttk.Checkbutton(
            ov_card,
            text="Sembunyikan overlay dari tangkapan layar OCR (anti-loop, Win10/11)",
            variable=self.var_ov_exclude,
        ).pack(anchor="w", pady=(4, 0))

        # Bagian 4: Hotkey Global
        hk_card = ttk.Frame(inner, style="Card.TFrame", padding=12)
        hk_card.pack(fill="x", pady=(0, 10))
        ttk.Label(hk_card, text="Hotkey Global (Aktif Saat Bermain Game)", style="Section.TLabel").pack(anchor="w", pady=(0, 8))

        hk_grid = ttk.Frame(hk_card, style="Card.TFrame")
        hk_grid.pack(fill="x")
        ttk.Label(hk_grid, text="Translate Sekali:", style="Card.TLabel").grid(row=0, column=0, sticky="w", pady=3)
        ttk.Entry(hk_grid, textvariable=self.var_hk_capture, width=16).grid(row=0, column=1, sticky="w", padx=8, pady=3)
        ttk.Label(hk_grid, text="Toggle Auto-Translate:", style="Card.TLabel").grid(row=0, column=2, sticky="w", pady=3)
        ttk.Entry(hk_grid, textvariable=self.var_hk_auto, width=16).grid(row=0, column=3, sticky="w", padx=8, pady=3)

        ttk.Label(hk_grid, text="Pilih Area Layar:", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Entry(hk_grid, textvariable=self.var_hk_select, width=16).grid(row=1, column=1, sticky="w", padx=8, pady=3)
        ttk.Label(hk_grid, text="Kunci/Tembus Klik Overlay:", style="Card.TLabel").grid(row=1, column=2, sticky="w", pady=3)
        ttk.Entry(hk_grid, textvariable=self.var_hk_lock, width=16).grid(row=1, column=3, sticky="w", padx=8, pady=3)

        ttk.Button(inner, text="💾 Simpan & Terapkan Semua Pengaturan", style="Success.TButton", command=self.save_and_apply_settings).pack(anchor="e", pady=(4, 8))

    def _build_profiles_tab(self) -> None:
        # Profil Game
        prof_card = ttk.Frame(self.tab_profiles, style="Card.TFrame", padding=12)
        prof_card.pack(fill="x", pady=(0, 10))
        ttk.Label(prof_card, text="Profil Area & Pengaturan Per Game", style="Section.TLabel").pack(anchor="w", pady=(0, 8))

        p_row = ttk.Frame(prof_card, style="Card.TFrame")
        p_row.pack(fill="x")
        ttk.Label(p_row, text="Nama Profil:", style="Card.TLabel").pack(side="left", padx=(0, 8))
        self.cb_profiles = ttk.Combobox(p_row, textvariable=self.var_profile_name, width=30)
        self.cb_profiles.pack(side="left", padx=(0, 8))
        ttk.Button(p_row, text="Simpan Profil", style="Accent.TButton", command=self._save_current_profile).pack(side="left", padx=(0, 6))
        ttk.Button(p_row, text="Muat Profil", command=self._load_selected_profile).pack(side="left", padx=(0, 6))
        ttk.Button(p_row, text="Hapus", command=self._delete_selected_profile).pack(side="left")

        # Kamus Istilah / Glossary
        gl_card = ttk.Frame(self.tab_profiles, style="Card.TFrame", padding=12)
        gl_card.pack(fill="both", expand=True)

        gl_hdr = ttk.Frame(gl_card, style="Card.TFrame")
        gl_hdr.pack(fill="x", pady=(0, 8))
        ttk.Label(gl_hdr, text="Kamus Istilah Game (Glossary)", style="Section.TLabel").pack(side="left")
        ttk.Button(gl_hdr, text="Muat Contoh Istilah RPG", command=self._load_sample_glossary).pack(side="right")

        form = ttk.Frame(gl_card, style="Card.TFrame")
        form.pack(fill="x", pady=(0, 8))
        ttk.Label(form, text="Kata Asli:", style="Card.TLabel").pack(side="left", padx=(0, 6))
        self.ent_gl_src = ttk.Entry(form, width=22)
        self.ent_gl_src.pack(side="left", padx=(0, 10))
        ttk.Label(form, text="Hasil Indonesia:", style="Card.TLabel").pack(side="left", padx=(0, 6))
        self.ent_gl_tgt = ttk.Entry(form, width=22)
        self.ent_gl_tgt.pack(side="left", padx=(0, 10))
        ttk.Button(form, text="+ Tambah", command=self._add_glossary_entry).pack(side="left", padx=(0, 6))
        ttk.Button(form, text="Hapus Terpilih", command=self._remove_glossary_entry).pack(side="left")

        self.tree_glossary = ttk.Treeview(gl_card, columns=("source", "target"), show="headings", height=10)
        self.tree_glossary.heading("source", text="Istilah Asli Game")
        self.tree_glossary.heading("target", text="Terjemahan / Pertahankan")
        self.tree_glossary.column("source", width=260)
        self.tree_glossary.column("target", width=260)
        self.tree_glossary.pack(fill="both", expand=True)

    def _build_history_tab(self) -> None:
        hdr = ttk.Frame(self.tab_history)
        hdr.pack(fill="x", pady=(0, 8))
        ttk.Label(hdr, text="Riwayat Terjemahan Sesi Ini", style="Section.TLabel").pack(side="left")
        ttk.Button(hdr, text="Bersihkan", command=self._clear_history).pack(side="right", padx=(6, 0))
        ttk.Button(hdr, text="Ekspor .txt", command=self._export_history).pack(side="right", padx=(6, 0))
        ttk.Button(hdr, text="Salin Terpilih", command=self._copy_selected_history).pack(side="right")

        self.tree_history = ttk.Treeview(
            self.tab_history,
            columns=("time", "original", "translated"),
            show="headings",
        )
        self.tree_history.heading("time", text="Waktu")
        self.tree_history.heading("original", text="Teks Asli")
        self.tree_history.heading("translated", text="Bahasa Indonesia")
        self.tree_history.column("time", width=85, stretch=False)
        self.tree_history.column("original", width=340)
        self.tree_history.column("translated", width=390)
        self.tree_history.pack(fill="both", expand=True)

    # --- Actions & Events ---

    def _detect_ocr_languages_async(self) -> None:
        def worker() -> None:
            try:
                langs = self.ocr_worker.get_available_languages()
                self.ui_queue.put(("ocr_langs", langs))
            except Exception as exc:
                self.ui_queue.put(("ocr_langs_err", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _register_hotkeys(self) -> None:
        self.hotkey_mgr.start(self.cfg["hotkeys"])
        if self.hotkey_mgr.failed_hotkeys:
            failed = ", ".join(self.hotkey_mgr.failed_hotkeys)
            self.var_status.set(f"Peringatan: Hotkey bentrok/gagal didaftarkan: {failed}")

    def _on_global_hotkey(self, action: str) -> None:
        self.ui_queue.put(("hotkey", action))

    def _process_ui_queue(self) -> None:
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "hotkey":
                    if payload == "capture":
                        self.trigger_single_capture()
                    elif payload == "auto_toggle":
                        self.toggle_auto_watch()
                    elif payload == "select_region":
                        self.start_region_selection()
                    elif payload == "overlay_lock":
                        self.toggle_overlay_lock()
                elif kind == "ocr_langs":
                    tags = [f"{x.get('name', x.get('tag'))} [{x.get('tag')}]" for x in payload]
                    tess_note = " | Tesseract: Terpasang" if find_tesseract_binary(self.var_tess_path.get()) else ""
                    self.lbl_win_ocr_langs.configure(
                        text=f"Bahasa Windows OCR terpasang: {', '.join(tags) if tags else 'Tidak ada'}{tess_note}"
                    )
                elif kind == "ocr_langs_err":
                    self.lbl_win_ocr_langs.configure(text=f"Info Windows OCR: {payload}")
                elif kind == "translation_done":
                    self._handle_translation_result(payload)
                elif kind == "translation_err":
                    self._busy = False
                    self.var_status.set(f"Gagal: {payload}")
                    self.overlay.set_status_message(f"[Info] {payload}")
        except queue.Empty:
            pass
        self.root.after(80, self._process_ui_queue)

    def _sync_quick_settings(self) -> None:
        self.cfg["source_lang"] = self._code_for_label(SUPPORTED_SOURCE_LANGUAGES, self.var_source_lang.get())
        self.cfg["translator_engine"] = self._code_for_label(TRANSLATOR_OPTIONS, self.var_trans_engine.get())
        self.cfg["preprocess_mode"] = self._code_for_label(PREPROCESS_OPTIONS, self.var_preprocess.get())
        self.cfg["clipboard_watch"] = bool(self.var_clipboard_watch.get())
        save_config(self.cfg)
        self._last_frame = None
        self._last_ocr_text = ""

    def save_and_apply_settings(self) -> None:
        self.cfg["ocr_engine"] = self._code_for_label(OCR_OPTIONS, self.var_ocr_engine.get())
        self.cfg["translator_engine"] = self._code_for_label(TRANSLATOR_OPTIONS, self.var_trans_engine.get())
        self.cfg["source_lang"] = self._code_for_label(SUPPORTED_SOURCE_LANGUAGES, self.var_source_lang.get())
        self.cfg["preprocess_mode"] = self._code_for_label(PREPROCESS_OPTIONS, self.var_preprocess.get())
        self.cfg["merge_lines"] = bool(self.var_merge_lines.get())
        self.cfg["auto_interval_ms"] = max(350, int(self.var_auto_interval.get()))
        self.cfg["diff_threshold"] = max(0.5, float(self.var_diff_thresh.get()))

        self.cfg["overlay"]["font_size"] = int(self.var_ov_font.get())
        self.cfg["overlay"]["opacity"] = float(self.var_ov_opacity.get())
        self.cfg["overlay"]["show_original"] = bool(self.var_ov_show_orig.get())
        self.cfg["overlay"]["exclude_from_capture"] = bool(self.var_ov_exclude.get())
        self.cfg["overlay"]["click_through"] = bool(self.var_ov_lock.get())
        self.cfg["overlay"]["visible"] = bool(self.var_ov_visible.get())

        self.cfg["api"] = {
            "gemini_key": self.var_gemini_key.get().strip(),
            "gemini_model": self.var_gemini_model.get().strip() or "gemini-2.5-flash",
            "openai_base_url": self.var_openai_url.get().strip() or "https://api.openai.com/v1",
            "openai_key": self.var_openai_key.get().strip(),
            "openai_model": self.var_openai_model.get().strip() or "gpt-4o-mini",
            "libretranslate_url": self.var_libre_url.get().strip(),
            "libretranslate_key": self.var_libre_key.get().strip(),
            "tesseract_path": self.var_tess_path.get().strip(),
        }

        self.cfg["hotkeys"] = {
            "capture": self.var_hk_capture.get().strip() or "F8",
            "auto_toggle": self.var_hk_auto.get().strip() or "F9",
            "select_region": self.var_hk_select.get().strip() or "F10",
            "overlay_lock": self.var_hk_lock.get().strip() or "F11",
        }

        save_config(self.cfg)
        clear_translation_cache()
        self.overlay.apply_settings(self.cfg["overlay"])
        self._register_hotkeys()
        self.var_status.set("Pengaturan disimpan dan diterapkan.")
        messagebox.showinfo("GameTranslateID", "Pengaturan berhasil disimpan dan diterapkan.")

    def start_region_selection(self) -> None:
        if self._snipper is not None and self._snipper.winfo_exists():
            return
        self.var_status.set("Pilih area subtitle/dialog pada layar game...")

        def on_done(region: tuple[int, int, int, int]) -> None:
            self._snipper = None
            self.cfg["capture_region"] = list(region)
            self.cfg["overlay"]["visible"] = True
            self.cfg["overlay"]["click_through"] = True
            save_config(self.cfg)
            self._last_frame = None
            self._last_ocr_text = ""
            self.var_ov_visible.set(True)
            self.var_ov_lock.set(True)
            self.overlay.apply_settings(self.cfg["overlay"])
            positioned = self.overlay.position_for_capture_region(region)
            self.cfg["overlay"]["x"] = positioned[0]
            self.cfg["overlay"]["y"] = positioned[1]
            self.cfg["overlay"]["width"] = positioned[2]
            self.cfg["overlay"]["height"] = positioned[3]
            save_config(self.cfg)
            self.overlay.activate_game_mode()
            self._refresh_region_label()
            self.var_status.set(
                f"Area dipilih: {region[2]}x{region[3]} px. "
                "Overlay terjemahan langsung aktif di dalam zona game."
            )
            self.start_auto_watch()
            self.root.withdraw()

        def on_cancel() -> None:
            self._snipper = None
            self.var_status.set("Pemilihan area dibatalkan.")

        self._snipper = RegionSnipper(self.root, on_selected=on_done, on_cancel=on_cancel)

    def _refresh_region_label(self) -> None:
        reg = self.cfg.get("capture_region")
        if reg and len(reg) == 4:
            self.lbl_region.configure(
                text=f"Area tangkapan aktif: X={reg[0]}, Y={reg[1]}, Lebar={reg[2]} px, Tinggi={reg[3]} px"
            )
        else:
            self.lbl_region.configure(text="Area tangkapan: Belum dipilih — tekan F10 atau klik 'Pilih Area'")

    def trigger_single_capture(self) -> None:
        reg = self.cfg.get("capture_region")
        if not reg or len(reg) != 4:
            self.var_status.set("Pilih area teks game terlebih dahulu (F10).")
            self.start_region_selection()
            return
        self._run_capture_pipeline(tuple(int(v) for v in reg), force=True)

    def toggle_auto_watch(self) -> None:
        if not self.auto_running:
            self.start_auto_watch()
        else:
            self.auto_running = False
            if self._auto_job_id is not None:
                self.root.after_cancel(self._auto_job_id)
                self._auto_job_id = None
            self.btn_auto.configure(text="▶ Auto-Translate (F9): MATI", style="TButton")
            self.var_status.set("Auto-Translate dimatikan.")

    def start_auto_watch(self) -> None:
        reg = self.cfg.get("capture_region")
        if not reg or len(reg) != 4:
            messagebox.showwarning("Area Belum Dipilih", "Silakan pilih area subtitle/dialog game dulu (tekan F10).")
            return
        if self._auto_job_id is not None:
            self.root.after_cancel(self._auto_job_id)
            self._auto_job_id = None
        self.auto_running = True
        self.btn_auto.configure(text="⏸ Auto-Translate (F9): AKTIF", style="Success.TButton")
        self.var_status.set("Auto-Translate AKTIF — menerjemahkan teks baru langsung ke overlay.")
        self._last_frame = None
        self._last_ocr_text = ""
        self._schedule_next_auto_tick(50)

    def _schedule_next_auto_tick(self, delay_ms: int | None = None) -> None:
        if not self.auto_running:
            return
        wait = delay_ms if delay_ms is not None else max(350, int(self.cfg.get("auto_interval_ms", 900)))
        self._auto_job_id = self.root.after(wait, self._auto_tick)

    def _auto_tick(self) -> None:
        if not self.auto_running:
            return
        reg = self.cfg.get("capture_region")
        if reg and len(reg) == 4 and not self._busy:
            self._run_capture_pipeline(tuple(int(v) for v in reg), force=False)
        self._schedule_next_auto_tick()

    def _run_capture_pipeline(self, region: tuple[int, int, int, int], force: bool) -> None:
        if self._busy:
            return
        try:
            raw_img = capture_region(region)
        except Exception as exc:
            self.var_status.set(f"Gagal menangkap layar: {exc}")
            return

        if not force:
            diff = compute_frame_diff(self._last_frame, raw_img)
            if diff < float(self.cfg.get("diff_threshold", 3.5)):
                return

        self._last_frame = raw_img
        self._update_preview_thumbnail(raw_img)
        self._busy = True
        self.var_status.set("Membaca teks layar & menerjemahkan ke Bahasa Indonesia...")

        cfg_snapshot = {
            **self.cfg,
            "api": dict(self.cfg["api"]),
        }
        glossary_snapshot = list(self.glossary)

        def worker() -> None:
            try:
                proc_img = preprocess_image(raw_img, cfg_snapshot.get("preprocess_mode", "auto"))
                ocr_engine = cfg_snapshot.get("ocr_engine", "windows_ocr")

                if ocr_engine == "vision_ai":
                    vis = recognize_and_translate_vision_ai(proc_img, cfg_snapshot, glossary_snapshot)
                    orig_text = vis.get("original", "")
                    tr_text = vis.get("translation", "")
                else:
                    if ocr_engine == "tesseract":
                        ocr_res = recognize_with_tesseract(
                            proc_img,
                            source_lang=cfg_snapshot.get("source_lang", "auto"),
                            custom_path=cfg_snapshot["api"].get("tesseract_path", ""),
                            merge_lines=bool(cfg_snapshot.get("merge_lines", True)),
                        )
                    else:
                        ocr_res = self.ocr_worker.recognize(
                            proc_img,
                            source_lang=cfg_snapshot.get("source_lang", "auto"),
                            merge_lines=bool(cfg_snapshot.get("merge_lines", True)),
                        )
                    orig_text = ocr_res.get("text", "").strip()
                    if not orig_text:
                        self.ui_queue.put(("translation_done", {"empty": True, "force": force}))
                        return
                    if not force and orig_text == self._last_ocr_text:
                        self.ui_queue.put(("translation_done", {"unchanged": True}))
                        return
                    tr_text = translate_text(orig_text, cfg_snapshot, glossary_snapshot)

                self.ui_queue.put(
                    ("translation_done", {"original": orig_text, "translated": tr_text})
                )
            except Exception as exc:
                self.ui_queue.put(("translation_err", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_translation_result(self, payload: dict[str, Any]) -> None:
        self._busy = False
        if payload.get("unchanged"):
            self.var_status.set("Auto-Translate: Teks dialog belum berubah.")
            return
        if payload.get("empty"):
            if payload.get("force"):
                self.var_status.set("Tidak ada teks terbaca di area tersebut. Coba ubah mode Filter Teks.")
                self.overlay.set_status_message("(Tidak ada teks terbaca di area tangkapan)")
            return

        orig = payload.get("original", "").strip()
        translated = payload.get("translated", "").strip()
        if orig:
            self._last_ocr_text = orig

        self.txt_original.delete("1.0", "end")
        self.txt_original.insert("1.0", orig)
        self.txt_translated.delete("1.0", "end")
        self.txt_translated.insert("1.0", translated)

        self.overlay.set_translation(orig, translated)
        self._add_history_entry(orig, translated)
        self.var_status.set("Terjemahan selesai.")

    def translate_manual_text(self) -> None:
        text = self.txt_original.get("1.0", "end").strip()
        if not text:
            return
        self._translate_text_async(text)

    def _translate_text_async(self, text: str) -> None:
        if self._busy:
            return
        self._busy = True
        self.var_status.set("Menerjemahkan teks...")
        cfg_snapshot = {**self.cfg, "api": dict(self.cfg["api"])}
        glossary_snapshot = list(self.glossary)

        def worker() -> None:
            try:
                tr = translate_text(text, cfg_snapshot, glossary_snapshot)
                self.ui_queue.put(("translation_done", {"original": text, "translated": tr}))
            except Exception as exc:
                self.ui_queue.put(("translation_err", str(exc)))

        threading.Thread(target=worker, daemon=True).start()

    def _poll_clipboard(self) -> None:
        if self.var_clipboard_watch.get() and not self._busy:
            try:
                clip = self.root.clipboard_get().strip()
            except Exception:
                clip = ""
            if clip and len(clip) <= 2000 and clip != self._last_clipboard_text:
                self._last_clipboard_text = clip
                self._translate_text_async(clip)
        self.root.after(700, self._poll_clipboard)

    def _update_preview_thumbnail(self, img: Image.Image) -> None:
        copy = img.copy()
        copy.thumbnail((320, 220), Image.Resampling.LANCZOS)
        self._preview_photo = ImageTk.PhotoImage(copy)
        self.lbl_preview_img.configure(image=self._preview_photo, text="")

    def toggle_overlay_lock(self) -> None:
        locked = not bool(self.cfg["overlay"].get("click_through", False))
        self.cfg["overlay"]["click_through"] = locked
        self.var_ov_lock.set(locked)
        save_config(self.cfg)
        self.overlay.apply_settings(self.cfg["overlay"])
        if locked:
            self.btn_lock.configure(text="🔒 Overlay Terkunci (F11)")
            self.var_status.set("Overlay terkunci (mode tembus klik aktif agar tidak mengganggu game).")
            self.overlay.activate_game_mode()
            self.root.withdraw()
        else:
            self.btn_lock.configure(text="🔓 Kunci Overlay (F11)")
            self.var_status.set("Overlay dibuka — Anda bisa menggeser atau mengubah ukuran overlay.")
            self.root.deiconify()

    def toggle_overlay_visibility(self) -> None:
        vis = not bool(self.cfg["overlay"].get("visible", True))
        self.cfg["overlay"]["visible"] = vis
        self.var_ov_visible.set(vis)
        save_config(self.cfg)
        self.overlay.apply_settings(self.cfg["overlay"])

    def _on_overlay_geometry_changed(self, x: int, y: int, w: int, h: int) -> None:
        self.cfg["overlay"]["x"] = x
        self.cfg["overlay"]["y"] = y
        self.cfg["overlay"]["width"] = w
        self.cfg["overlay"]["height"] = h
        save_config(self.cfg)

    def copy_current_translation(self) -> None:
        text = self.txt_translated.get("1.0", "end").strip()
        if not text:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._last_clipboard_text = text
        self.var_status.set("Terjemahan disalin ke clipboard.")

    def _browse_tesseract(self) -> None:
        path = filedialog.askopenfilename(
            title="Pilih tesseract.exe",
            filetypes=[("Executable", "*.exe"), ("All files", "*.*")],
        )
        if path:
            self.var_tess_path.set(path)

    # --- Profiles & Glossary ---

    def _refresh_profiles_combo(self) -> None:
        self.cb_profiles.configure(values=sorted(self.profiles.keys()))

    def _save_current_profile(self) -> None:
        name = self.var_profile_name.get().strip()
        if not name:
            messagebox.showwarning("Nama Kosong", "Masukkan nama profil game (mis. 'JRPG Subtitle').")
            return
        self.profiles[name] = {
            "capture_region": self.cfg.get("capture_region"),
            "source_lang": self.cfg.get("source_lang", "auto"),
            "preprocess_mode": self.cfg.get("preprocess_mode", "auto"),
            "ocr_engine": self.cfg.get("ocr_engine", "windows_ocr"),
            "translator_engine": self.cfg.get("translator_engine", "google"),
        }
        save_profiles(self.profiles)
        self._refresh_profiles_combo()
        self.var_status.set(f"Profil '{name}' disimpan.")

    def _load_selected_profile(self) -> None:
        name = self.var_profile_name.get().strip()
        prof = self.profiles.get(name)
        if not prof:
            messagebox.showwarning("Tidak Ditemukan", "Pilih nama profil yang sudah tersimpan.")
            return
        for key in ("capture_region", "source_lang", "preprocess_mode", "ocr_engine", "translator_engine"):
            if key in prof:
                self.cfg[key] = prof[key]
        self.var_source_lang.set(self._label_for_code(SUPPORTED_SOURCE_LANGUAGES, self.cfg["source_lang"]))
        self.var_preprocess.set(self._label_for_code(PREPROCESS_OPTIONS, self.cfg["preprocess_mode"]))
        self.var_ocr_engine.set(self._label_for_code(OCR_OPTIONS, self.cfg["ocr_engine"]))
        self.var_trans_engine.set(self._label_for_code(TRANSLATOR_OPTIONS, self.cfg["translator_engine"]))
        save_config(self.cfg)
        self._refresh_region_label()
        self.var_status.set(f"Profil '{name}' dimuat.")

    def _delete_selected_profile(self) -> None:
        name = self.var_profile_name.get().strip()
        if name in self.profiles:
            del self.profiles[name]
            save_profiles(self.profiles)
            self.var_profile_name.set("")
            self._refresh_profiles_combo()
            self.var_status.set(f"Profil '{name}' dihapus.")

    def _refresh_glossary_tree(self) -> None:
        for row in self.tree_glossary.get_children():
            self.tree_glossary.delete(row)
        for item in self.glossary:
            self.tree_glossary.insert("", "end", values=(item["source"], item["target"]))

    def _add_glossary_entry(self) -> None:
        src = self.ent_gl_src.get().strip()
        tgt = self.ent_gl_tgt.get().strip() or src
        if not src:
            return
        self.glossary = [g for g in self.glossary if g["source"].lower() != src.lower()]
        self.glossary.append({"source": src, "target": tgt})
        save_glossary(self.glossary)
        clear_translation_cache()
        self.ent_gl_src.delete(0, "end")
        self.ent_gl_tgt.delete(0, "end")
        self._refresh_glossary_tree()

    def _remove_glossary_entry(self) -> None:
        selected = self.tree_glossary.selection()
        if not selected:
            return
        to_remove = {str(self.tree_glossary.item(sid, "values")[0]).lower() for sid in selected}
        self.glossary = [g for g in self.glossary if g["source"].lower() not in to_remove]
        save_glossary(self.glossary)
        clear_translation_cache()
        self._refresh_glossary_tree()

    def _load_sample_glossary(self) -> None:
        samples = [
            {"source": "HP", "target": "HP"},
            {"source": "MP", "target": "MP"},
            {"source": "EXP", "target": "EXP"},
            {"source": "Quest", "target": "Misi"},
            {"source": "Guild", "target": "Serikat"},
            {"source": "Inventory", "target": "Tas"},
            {"source": "Save Game", "target": "Simpan Game"},
        ]
        existing = {g["source"].lower() for g in self.glossary}
        for item in samples:
            if item["source"].lower() not in existing:
                self.glossary.append(item)
        save_glossary(self.glossary)
        clear_translation_cache()
        self._refresh_glossary_tree()

    # --- History ---

    def _add_history_entry(self, original: str, translated: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self._history.insert(0, {"time": stamp, "original": original, "translated": translated})
        self.tree_history.insert("", 0, values=(stamp, original, translated))
        if len(self._history) > 250:
            self._history.pop()
            children = self.tree_history.get_children()
            if children:
                self.tree_history.delete(children[-1])

    def _copy_selected_history(self) -> None:
        sel = self.tree_history.selection()
        if not sel:
            return
        vals = self.tree_history.item(sel[0], "values")
        if len(vals) >= 3:
            self.root.clipboard_clear()
            self.root.clipboard_append(f"{vals[1]}\n-> {vals[2]}")
            self.var_status.set("Item riwayat disalin ke clipboard.")

    def _export_history(self) -> None:
        if not self._history:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text File", "*.txt")],
            initialfile="riwayat_translate_game.txt",
        )
        if not path:
            return
        lines = [f"[{h['time']}]\nAsli: {h['original']}\nID  : {h['translated']}\n" for h in reversed(self._history)]
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines))
        self.var_status.set(f"Riwayat diekspor ke {path}")

    def _clear_history(self) -> None:
        self._history.clear()
        for row in self.tree_history.get_children():
            self.tree_history.delete(row)

    def on_close(self) -> None:
        self.auto_running = False
        if self._auto_job_id is not None:
            try:
                self.root.after_cancel(self._auto_job_id)
            except Exception:
                pass
        self.hotkey_mgr.stop()
        self.ocr_worker.close()
        save_config(self.cfg)
        self.root.destroy()
