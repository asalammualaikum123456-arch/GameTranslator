from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path
from typing import Any

if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA", APP_DIR)) / "GameTranslator" / "data"
else:
    APP_DIR = Path(__file__).resolve().parent.parent
    DATA_DIR = APP_DIR / "data"
CONFIG_PATH = DATA_DIR / "config.json"
PROFILES_PATH = DATA_DIR / "profiles.json"
GLOSSARY_PATH = DATA_DIR / "glossary.json"

SUPPORTED_SOURCE_LANGUAGES: list[tuple[str, str]] = [
    ("auto", "Deteksi Otomatis"),
    ("en", "Inggris (English)"),
    ("ja", "Jepang (日本語)"),
    ("zh-CN", "Mandarin Sederhana (简体中文)"),
    ("zh-TW", "Mandarin Tradisional (繁體中文)"),
    ("ko", "Korea (한국어)"),
    ("ru", "Rusia (Русский)"),
    ("es", "Spanyol (Español)"),
    ("fr", "Prancis (Français)"),
    ("de", "Jerman (Deutsch)"),
    ("th", "Thai (ไทย)"),
    ("vi", "Vietnam (Tiếng Việt)"),
]

DEFAULT_CONFIG: dict[str, Any] = {
    "source_lang": "auto",
    "target_lang": "id",
    "ocr_engine": "windows_ocr",
    "translator_engine": "google",
    "preprocess_mode": "auto",
    "capture_region": None,
    "auto_interval_ms": 900,
    "diff_threshold": 1.5,
    "clipboard_watch": False,
    "merge_lines": True,
    "hotkeys": {
        "capture": "F8",
        "auto_toggle": "F9",
        "select_region": "F10",
        "overlay_lock": "F11",
    },
    "overlay": {
        "visible": True,
        "click_through": False,
        "exclude_from_capture": True,
        "x": 220,
        "y": 700,
        "width": 860,
        "height": 155,
        "font_size": 16,
        "opacity": 0.86,
        "bg_color": "#0B1220",
        "text_color": "#F8FAFC",
        "orig_color": "#94A3B8",
        "show_original": True,
    },
    "api": {
        "gemini_key": "",
        "gemini_model": "gemini-2.5-flash",
        "openai_base_url": "https://api.openai.com/v1",
        "openai_key": "",
        "openai_model": "gpt-4o-mini",
        "libretranslate_url": "https://libretranslate.com/translate",
        "libretranslate_key": "",
        "tesseract_path": "",
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    ensure_data_dir()
    if not path.exists():
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        save_config(cfg, path)
        return cfg
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return copy.deepcopy(DEFAULT_CONFIG)
        return _deep_merge(DEFAULT_CONFIG, raw)
    except (OSError, json.JSONDecodeError):
        return copy.deepcopy(DEFAULT_CONFIG)


def save_config(cfg: dict[str, Any], path: Path = CONFIG_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def load_profiles(path: Path = PROFILES_PATH) -> dict[str, dict[str, Any]]:
    ensure_data_dir()
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_profiles(profiles: dict[str, dict[str, Any]], path: Path = PROFILES_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(profiles, indent=2, ensure_ascii=False), encoding="utf-8")


def load_glossary(path: Path = GLOSSARY_PATH) -> list[dict[str, str]]:
    ensure_data_dir()
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            return []
        cleaned: list[dict[str, str]] = []
        for item in raw:
            if isinstance(item, dict) and item.get("source"):
                cleaned.append({
                    "source": str(item["source"]),
                    "target": str(item.get("target", item["source"])),
                })
        return cleaned
    except (OSError, json.JSONDecodeError):
        return []


def save_glossary(entries: list[dict[str, str]], path: Path = GLOSSARY_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
