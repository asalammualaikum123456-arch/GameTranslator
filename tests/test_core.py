from __future__ import annotations

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

from app.capture import compute_frame_diff, preprocess_image
from app.config import DEFAULT_CONFIG, load_config, load_glossary, load_profiles, save_config, save_glossary, save_profiles
from app.ocr_engine import WindowsOcrWorker, clean_ocr_text, resolve_winrt_lang_tag
from app.translator import (
    apply_glossary_placeholders,
    clear_translation_cache,
    restore_glossary_placeholders,
    translate_text,
)
from app.win_utils import parse_hotkey


class CoreTests(unittest.TestCase):
    def test_config_glossary_profiles_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_path = root / "config.json"
            prof_path = root / "profiles.json"
            gl_path = root / "glossary.json"

            cfg = load_config(cfg_path)
            self.assertEqual(cfg["target_lang"], "id")
            cfg["source_lang"] = "ja"
            save_config(cfg, cfg_path)
            self.assertEqual(load_config(cfg_path)["source_lang"], "ja")

            profiles = {"RPG": {"capture_region": [10, 20, 300, 100], "source_lang": "en"}}
            save_profiles(profiles, prof_path)
            self.assertEqual(load_profiles(prof_path)["RPG"]["source_lang"], "en")

            glossary = [{"source": "Guild", "target": "Serikat"}]
            save_glossary(glossary, gl_path)
            self.assertEqual(load_glossary(gl_path)[0]["target"], "Serikat")

    def test_parse_hotkey(self) -> None:
        self.assertIsNotNone(parse_hotkey("F8"))
        self.assertIsNotNone(parse_hotkey("Ctrl+Shift+T"))
        self.assertIsNone(parse_hotkey("INVALID_KEY_XYZ"))

    def test_preprocess_and_diff(self) -> None:
        try:
            font = ImageFont.truetype("arial.ttf", 28)
        except OSError:
            font = ImageFont.load_default()
        img1 = Image.new("RGB", (400, 120), color=(15, 15, 15))
        draw = ImageDraw.Draw(img1)
        draw.text((20, 35), "Hello Adventurer!", fill=(255, 255, 255), font=font)

        img2 = Image.new("RGB", (400, 120), color=(15, 15, 15))
        draw2 = ImageDraw.Draw(img2)
        draw2.text((20, 35), "Attack the Dragon now!", fill=(255, 255, 255), font=font)

        self.assertEqual(compute_frame_diff(img1, img1), 0.0)
        self.assertGreater(compute_frame_diff(img1, img2), 1.5)

        proc = preprocess_image(img1, "light_on_dark")
        self.assertEqual(proc.size, (800, 240))

    def test_clean_ocr_text_and_lang_resolution(self) -> None:
        merged = clean_ocr_text("", ["Press Enter to", "continue your quest."], merge_lines=True)
        self.assertEqual(merged, "Press Enter to continue your quest.")

        cjk = clean_ocr_text("", ["勇者よ、", "目を覚ませ！"], merge_lines=True)
        self.assertEqual(cjk, "勇者よ、目を覚ませ！")

        self.assertEqual(resolve_winrt_lang_tag("en", ["en-GB", "en-US"]), "en-US")

    def test_glossary_placeholders_and_cache(self) -> None:
        clear_translation_cache()
        glossary = [{"source": "Health Potion", "target": "Ramuan Nyawa"}, {"source": "HP", "target": "HP"}]
        masked, mapping = apply_glossary_placeholders("Use Health Potion to restore HP.", glossary)
        self.assertNotIn("Health Potion", masked)
        restored = restore_glossary_placeholders(masked, mapping)
        self.assertIn("Ramuan Nyawa", restored)
        self.assertIn("HP", restored)

        cfg = dict(DEFAULT_CONFIG)
        cfg["translator_engine"] = "google"
        with patch("app.translator._translate_google", return_value="Gunakan ZXQ0QXZ untuk memulihkan ZXQ1QXZ.") as mock_tr:
            out1 = translate_text("Use Health Potion to restore HP.", cfg, glossary)
            out2 = translate_text("Use Health Potion to restore HP.", cfg, glossary)
            self.assertEqual(out1, "Gunakan Ramuan Nyawa untuk memulihkan HP.")
            self.assertEqual(out1, out2)
            self.assertEqual(mock_tr.call_count, 1)

    def test_winrt_ocr_worker_real_image(self) -> None:
        img = Image.new("RGB", (640, 160), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("arial.ttf", 44)
        except OSError:
            font = ImageFont.load_default()
        draw.text((30, 50), "PRESS START TO PLAY", fill=(0, 0, 0), font=font)

        worker = WindowsOcrWorker()
        try:
            langs = worker.get_available_languages()
            self.assertTrue(len(langs) > 0)
            res = worker.recognize(img, source_lang="en")
            self.assertIn("PRESS", res["text"].upper())
            self.assertIn("PLAY", res["text"].upper())
        finally:
            worker.close()


if __name__ == "__main__":
    unittest.main()
