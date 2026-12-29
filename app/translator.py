from __future__ import annotations

from collections import OrderedDict
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class TranslationCache:
    """Cache LRU thread-safe agar kalimat UI game yang berulang instan diterjemahkan."""

    def __init__(self, max_size: int = 1000) -> None:
        self._max_size = max_size
        self._data: OrderedDict[tuple[str, str, str, str], str] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: tuple[str, str, str, str]) -> str | None:
        with self._lock:
            val = self._data.get(key)
            if val is not None:
                self._data.move_to_end(key)
            return val

    def set(self, key: tuple[str, str, str, str], value: str) -> None:
        with self._lock:
            self._data[key] = value
            self._data.move_to_end(key)
            while len(self._data) > self._max_size:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


_CACHE = TranslationCache()


def clear_translation_cache() -> None:
    _CACHE.clear()


def apply_glossary_placeholders(
    text: str, glossary: list[dict[str, str]]
) -> tuple[str, dict[str, str]]:
    """Lindungi istilah kamus game dengan placeholder sebelum diterjemahkan."""
    if not glossary or not text:
        return text, {}

    # Urutkan istilah terpanjang dulu agar frase lebih spesifik diprioritaskan
    sorted_items = sorted(
        (g for g in glossary if g.get("source")),
        key=lambda g: len(g["source"]),
        reverse=True,
    )
    mapping: dict[str, str] = {}
    working = text
    for idx, item in enumerate(sorted_items):
        src = item["source"]
        tgt = item.get("target", src)
        token = f"ZXQ{idx}QXZ"
        # Gunakan batas kata untuk ASCII agar tidak memotong substring di tengah kata
        if re.fullmatch(r"[A-Za-z0-9_ ]+", src):
            pattern = re.compile(rf"(?<!\w){re.escape(src)}(?!\w)", flags=re.IGNORECASE)
        else:
            pattern = re.compile(re.escape(src))
        if pattern.search(working):
            working = pattern.sub(token, working)
            mapping[token] = tgt
    return working, mapping


def restore_glossary_placeholders(text: str, mapping: dict[str, str]) -> str:
    if not mapping or not text:
        return text
    result = text
    for token, target in mapping.items():
        result = re.sub(re.escape(token), target, result, flags=re.IGNORECASE)
    return result


def _split_chunks(text: str, max_len: int = 1600) -> list[str]:
    if len(text) <= max_len:
        return [text]
    chunks: list[str] = []
    current = ""
    for part in re.split(r"(\n+|(?<=[.!?。！？])\s+)", text):
        if len(current) + len(part) <= max_len:
            current += part
        else:
            if current.strip():
                chunks.append(current.strip())
            current = part
    if current.strip():
        chunks.append(current.strip())
    return chunks or [text]


def _translate_google(text: str, source_lang: str, target_lang: str) -> str:
    sl = source_lang or "auto"
    tl = target_lang or "id"
    out_parts: list[str] = []
    for chunk in _split_chunks(text, max_len=1500):
        params = urllib.parse.urlencode(
            {
                "client": "gtx",
                "sl": sl,
                "tl": tl,
                "dt": "t",
                "q": chunk,
            }
        )
        url = f"https://translate.googleapis.com/translate_a/single?{params}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        segments = payload[0] if isinstance(payload, list) and payload else []
        translated = "".join(seg[0] for seg in segments if isinstance(seg, list) and seg[0])
        out_parts.append(translated)
    return "\n".join(out_parts).strip()


def _translate_mymemory(text: str, source_lang: str, target_lang: str) -> str:
    sl = "en" if source_lang in ("", "auto") else source_lang
    tl = target_lang or "id"
    params = urllib.parse.urlencode({"q": text[:490], "langpair": f"{sl}|{tl}"})
    url = f"https://api.mymemory.translated.net/get?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "GameTranslateID/1.0"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("responseStatus") != 200:
        raise RuntimeError(data.get("responseDetails") or "MyMemory gagal menerjemahkan.")
    return str(data.get("responseData", {}).get("translatedText", "")).strip()


def _translate_libretranslate(
    text: str, source_lang: str, target_lang: str, api_cfg: dict[str, Any]
) -> str:
    url = str(api_cfg.get("libretranslate_url", "https://libretranslate.com/translate")).strip()
    if not url:
        raise RuntimeError("URL LibreTranslate belum diisi.")
    sl = "auto" if not source_lang else source_lang.split("-")[0]
    body: dict[str, Any] = {
        "q": text,
        "source": sl,
        "target": target_lang or "id",
        "format": "text",
    }
    api_key = str(api_cfg.get("libretranslate_key", "")).strip()
    if api_key:
        body["api_key"] = api_key
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "translatedText" not in data:
        raise RuntimeError(data.get("error", "LibreTranslate tidak mengembalikan hasil."))
    return str(data["translatedText"]).strip()


def _build_llm_prompt(text: str, source_lang: str, glossary: list[dict[str, str]]) -> str:
    glossary_note = ""
    if glossary:
        pairs = "; ".join(f"{g['source']} -> {g['target']}" for g in glossary[:50])
        glossary_note = f"\nIkuti kamus istilah wajib berikut: {pairs}."
    return (
        "Kamu adalah penerjemah profesional lokalisasi game PC ke Bahasa Indonesia. "
        "Terjemahkan teks dialog/UI game berikut secara alami, ringkas, dan sesuai konteks game "
        f"(petunjuk bahasa sumber: {source_lang}). "
        "Jawab HANYA dengan hasil terjemahan Bahasa Indonesia tanpa penjelasan tambahan."
        f"{glossary_note}\n\nTeks:\n{text}"
    )


def _translate_gemini(
    text: str, source_lang: str, api_cfg: dict[str, Any], glossary: list[dict[str, str]]
) -> str:
    key = str(api_cfg.get("gemini_key", "")).strip()
    if not key:
        raise RuntimeError("Gemini API Key belum diisi di tab Pengaturan.")
    model = str(api_cfg.get("gemini_model", "gemini-2.5-flash")).strip() or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    body = {
        "contents": [{"parts": [{"text": _build_llm_prompt(text, source_lang, glossary)}]}],
        "generationConfig": {"temperature": 0.2},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Error Gemini ({exc.code}): {detail[:220]}") from exc
    parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts).strip()


def _translate_openai_compat(
    text: str, source_lang: str, api_cfg: dict[str, Any], glossary: list[dict[str, str]]
) -> str:
    key = str(api_cfg.get("openai_key", "")).strip()
    if not key:
        raise RuntimeError("OpenAI / Compatible API Key belum diisi di tab Pengaturan.")
    base_url = str(api_cfg.get("openai_base_url", "https://api.openai.com/v1")).rstrip("/")
    model = str(api_cfg.get("openai_model", "gpt-4o-mini")).strip() or "gpt-4o-mini"
    body = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "user", "content": _build_llm_prompt(text, source_lang, glossary)}
        ],
    }
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Error OpenAI API ({exc.code}): {detail[:220]}") from exc
    return str(data["choices"][0]["message"]["content"]).strip()


def translate_text(
    text: str,
    cfg: dict[str, Any],
    glossary: list[dict[str, str]] | None = None,
) -> str:
    """Terjemahkan teks ke Bahasa Indonesia menggunakan engine yang dipilih."""
    cleaned = text.strip()
    if not cleaned:
        return ""

    engine = cfg.get("translator_engine", "google")
    source_lang = cfg.get("source_lang", "auto")
    target_lang = cfg.get("target_lang", "id")
    api_cfg = cfg.get("api", {})
    glossary_list = glossary or []

    glossary_sig = json.dumps(glossary_list, sort_keys=True, ensure_ascii=False)
    cache_key = (engine, source_lang, f"{target_lang}:{glossary_sig}", cleaned)
    cached = _CACHE.get(cache_key)
    if cached is not None:
        return cached

    if engine == "gemini":
        result = _translate_gemini(cleaned, source_lang, api_cfg, glossary_list)
    elif engine == "openai_compat":
        result = _translate_openai_compat(cleaned, source_lang, api_cfg, glossary_list)
    else:
        prepared, mapping = apply_glossary_placeholders(cleaned, glossary_list)
        if engine == "mymemory":
            raw_tr = _translate_mymemory(prepared, source_lang, target_lang)
        elif engine == "libretranslate":
            raw_tr = _translate_libretranslate(prepared, source_lang, target_lang, api_cfg)
        else:
            raw_tr = _translate_google(prepared, source_lang, target_lang)
        result = restore_glossary_placeholders(raw_tr, mapping)

    if result:
        _CACHE.set(cache_key, result)
    return result
