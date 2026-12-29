from __future__ import annotations

import base64
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
import sys
from pathlib import Path
from typing import Any

from PIL import Image

if getattr(sys, "frozen", False):
    _bundle_dir = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    _worker_candidates = (
        _bundle_dir / "app" / "winrt_ocr_worker.ps1",
        _bundle_dir / "winrt_ocr_worker.ps1",
        Path(sys.executable).resolve().parent / "app" / "winrt_ocr_worker.ps1",
    )
    WORKER_SCRIPT = next((path for path in _worker_candidates if path.is_file()), _worker_candidates[0])
else:
    WORKER_SCRIPT = Path(__file__).resolve().parent / "winrt_ocr_worker.ps1"
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

_WINRT_LANG_PREFIXES: dict[str, list[str]] = {
    "en": ["en-US", "en-GB", "en"],
    "ja": ["ja", "ja-JP"],
    "zh-CN": ["zh-Hans-CN", "zh-Hans", "zh-CN", "zh"],
    "zh-TW": ["zh-Hant-TW", "zh-Hant", "zh-TW"],
    "ko": ["ko", "ko-KR"],
    "ru": ["ru", "ru-RU"],
    "es": ["es-ES", "es-MX", "es"],
    "fr": ["fr-FR", "fr"],
    "de": ["de-DE", "de"],
    "th": ["th", "th-TH"],
    "vi": ["vi", "vi-VN"],
}

_TESS_LANG_MAP: dict[str, str] = {
    "auto": "eng",
    "en": "eng",
    "ja": "jpn",
    "zh-CN": "chi_sim",
    "zh-TW": "chi_tra",
    "ko": "kor",
    "ru": "rus",
    "es": "spa",
    "fr": "fra",
    "de": "deu",
    "th": "tha",
    "vi": "vie",
}


def clean_ocr_text(text: str, lines: list[str] | None = None, merge_lines: bool = True) -> str:
    """Rapikan hasil OCR game dan gabungkan baris dialog yang terpotong."""
    if lines:
        cleaned_lines = [re.sub(r"\s+", " ", ln).strip() for ln in lines if ln and ln.strip()]
    else:
        cleaned_lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines() if ln and ln.strip()]

    if not cleaned_lines:
        return ""
    if not merge_lines:
        return "\n".join(cleaned_lines)

    # Deteksi teks CJK/Jepang/Korea agar penggabungan tidak menyisipkan spasi berlebih
    joined_probe = "".join(cleaned_lines)
    cjk_count = len(re.findall(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]", joined_probe))
    if cjk_count > len(joined_probe) * 0.35:
        return "".join(cleaned_lines)

    result = cleaned_lines[0]
    for nxt in cleaned_lines[1:]:
        if result.endswith("-") and not result.endswith("--"):
            result = result[:-1] + nxt
        else:
            result = f"{result} {nxt}"
    return result.strip()


def resolve_winrt_lang_tag(source_lang: str, available_tags: list[str]) -> str:
    if source_lang == "auto" or not available_tags:
        return "auto"
    candidates = _WINRT_LANG_PREFIXES.get(source_lang, [source_lang])
    lower_map = {tag.lower(): tag for tag in available_tags}
    for cand in candidates:
        if cand.lower() in lower_map:
            return lower_map[cand.lower()]
    prefix = source_lang.split("-")[0].lower()
    for tag in available_tags:
        if tag.lower().startswith(prefix):
            return tag
    return source_lang


class WindowsOcrWorker:
    """Worker persisten untuk Windows WinRT OCR agar pembacaan layar cepat (<100ms)."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self._cached_langs: list[dict[str, str]] | None = None

    def _ensure_started(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        self._proc = subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(WORKER_SCRIPT),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
        )
        assert self._proc.stdout is not None
        ready_line = self._proc.stdout.readline().strip()
        if not ready_line:
            err = self._proc.stderr.read() if self._proc.stderr else ""
            raise RuntimeError(f"Worker Windows OCR gagal dimulai: {err.strip()}")

    def _request(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._ensure_started()
            assert self._proc is not None and self._proc.stdin and self._proc.stdout
            try:
                self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
                self._proc.stdin.flush()
                line = self._proc.stdout.readline()
                if not line:
                    raise EOFError("Worker OCR berhenti.")
                return json.loads(line)
            except Exception:
                self.close()
                raise

    def get_available_languages(self) -> list[dict[str, str]]:
        if self._cached_langs is not None:
            return self._cached_langs
        resp = self._request({"cmd": "langs"})
        if resp.get("ok"):
            langs = resp.get("languages") or []
            if isinstance(langs, dict):
                langs = [langs]
            self._cached_langs = langs
            return langs
        return []

    def recognize(self, image: Image.Image, source_lang: str = "auto", merge_lines: bool = True) -> dict[str, Any]:
        langs = self.get_available_languages()
        avail_tags = [item["tag"] for item in langs if "tag" in item]
        target_tag = resolve_winrt_lang_tag(source_lang, avail_tags)

        if source_lang != "auto" and avail_tags and target_tag == source_lang:
            if not any(t.lower().startswith(source_lang.split("-")[0].lower()) for t in avail_tags):
                installed_str = ", ".join(avail_tags) if avail_tags else "tidak ada"
                raise RuntimeError(
                    f"Paket bahasa OCR '{source_lang}' belum terpasang di Windows.\n"
                    f"Bahasa terpasang saat ini: {installed_str}.\n"
                    "Tambahkan bahasa di Windows Settings -> Time & Language -> Language & region, "
                    "atau gunakan mode Vision AI / Tesseract."
                )

        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                tmp_path = tmp.name
            image.save(tmp_path, format="PNG")
            resp = self._request({"cmd": "ocr", "path": tmp_path, "lang": target_tag})
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

        if not resp.get("ok"):
            raise RuntimeError(resp.get("error", "Windows OCR gagal membaca gambar."))

        raw_lines = resp.get("lines") or []
        if isinstance(raw_lines, str):
            raw_lines = [raw_lines]
        cleaned = clean_ocr_text(resp.get("text", ""), raw_lines, merge_lines=merge_lines)
        return {
            "text": cleaned,
            "detected_lang": resp.get("lang", target_tag),
        }

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                if proc.stdin and proc.poll() is None:
                    proc.stdin.write('{"cmd":"quit"}\n')
                    proc.stdin.flush()
            except Exception:
                pass
            try:
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.terminate()
                    proc.wait(timeout=1.5)
                except Exception:
                    pass
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass


def find_tesseract_binary(custom_path: str = "") -> str | None:
    if custom_path and Path(custom_path).is_file():
        return custom_path
    in_path = shutil.which("tesseract")
    if in_path:
        return in_path
    default_win = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if default_win.is_file():
        return str(default_win)
    return None


def recognize_with_tesseract(
    image: Image.Image,
    source_lang: str = "auto",
    custom_path: str = "",
    merge_lines: bool = True,
) -> dict[str, Any]:
    binary = find_tesseract_binary(custom_path)
    if not binary:
        raise RuntimeError(
            "Tesseract OCR belum ditemukan. Install Tesseract OCR atau atur lokasi tesseract.exe di tab Pengaturan."
        )
    tess_lang = _TESS_LANG_MAP.get(source_lang, "eng")
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_path = tmp.name
        image.save(tmp_path, format="PNG")
        proc = subprocess.run(
            [binary, tmp_path, "stdout", "-l", tess_lang, "--psm", "6"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or "Tesseract gagal memproses gambar.")
        cleaned = clean_ocr_text(proc.stdout, merge_lines=merge_lines)
        return {"text": cleaned, "detected_lang": tess_lang}
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _image_to_base64_png(image: Image.Image) -> str:
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def recognize_and_translate_vision_ai(
    image: Image.Image,
    cfg: dict[str, Any],
    glossary: list[dict[str, str]],
) -> dict[str, str]:
    """Baca teks screenshot game sekaligus terjemahkan ke Bahasa Indonesia via Vision AI."""
    api_cfg = cfg.get("api", {})
    translator_engine = cfg.get("translator_engine", "gemini")
    source_lang = cfg.get("source_lang", "auto")
    img_b64 = _image_to_base64_png(image)

    glossary_hint = ""
    if glossary:
        pairs = ", ".join(f"{g['source']} => {g['target']}" for g in glossary[:40])
        glossary_hint = f"\nUse these exact term mappings if present: {pairs}."

    prompt = (
        "Read all game dialogue, subtitle, or UI text visible in this screenshot "
        f"(source language hint: {source_lang}) and translate it naturally into Bahasa Indonesia "
        "suitable for PC gaming localization. "
        "Respond ONLY with valid JSON in this exact format: "
        '{"original": "<extracted text or empty string>", "translation": "<Indonesian translation or empty string>"}'
        f"{glossary_hint}"
    )

    if translator_engine == "openai_compat" and api_cfg.get("openai_key"):
        base_url = str(api_cfg.get("openai_base_url", "https://api.openai.com/v1")).rstrip("/")
        model = str(api_cfg.get("openai_model", "gpt-4o-mini"))
        body = {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img_b64}"}},
                    ],
                }
            ],
        }
        req = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_cfg['openai_key']}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        return _parse_vision_json(content)

    gemini_key = str(api_cfg.get("gemini_key", "")).strip()
    if not gemini_key:
        raise RuntimeError(
            "Mode Vision AI membutuhkan Gemini API Key (atau OpenAI API Key) di tab Pengaturan."
        )
    model = str(api_cfg.get("gemini_model", "gemini-2.5-flash")).strip() or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
    body = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": "image/png", "data": img_b64}},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.2},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Error Gemini Vision ({exc.code}): {detail[:250]}") from exc

    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError("Gemini Vision tidak mengembalikan hasil.")
    parts = candidates[0].get("content", {}).get("parts", [])
    raw_text = "".join(p.get("text", "") for p in parts)
    return _parse_vision_json(raw_text)


def _parse_vision_json(raw: str) -> dict[str, str]:
    cleaned = raw.strip()
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group(0))
            return {
                "original": str(parsed.get("original", "")).strip(),
                "translation": str(parsed.get("translation", "")).strip(),
            }
        except json.JSONDecodeError:
            pass
    return {"original": "", "translation": cleaned}
