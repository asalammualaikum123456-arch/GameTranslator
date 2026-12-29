from __future__ import annotations

from PIL import Image, ImageEnhance, ImageFilter, ImageGrab, ImageOps


def capture_region(region: tuple[int, int, int, int]) -> Image.Image:
    """Ambil tangkapan layar pada area (x, y, width, height) lintas monitor."""
    x, y, w, h = region
    if w <= 1 or h <= 1:
        raise ValueError("Ukuran area tangkapan terlalu kecil.")
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True)
    return img.convert("RGB")


def preprocess_image(img: Image.Image, mode: str = "auto") -> Image.Image:
    """Optimalkan gambar subtitle game agar lebih akurat dibaca OCR."""
    work = img.convert("RGB")

    if mode == "none":
        return work

    # Upscale teks game kecil agar detail huruf lebih terbaca oleh OCR
    w, h = work.size
    if mode in ("auto", "light_on_dark", "dark_on_light", "upscale_2x") and (w < 1400 or h < 360):
        scale = 2
        work = work.resize((w * scale, h * scale), Image.Resampling.LANCZOS)

    if mode == "light_on_dark":
        gray = ImageOps.grayscale(work)
        inv = ImageOps.invert(gray)
        inv = ImageOps.autocontrast(inv, cutoff=2)
        inv = ImageEnhance.Contrast(inv).enhance(1.45)
        return inv.convert("RGB")

    if mode == "dark_on_light":
        gray = ImageOps.grayscale(work)
        gray = ImageOps.autocontrast(gray, cutoff=2)
        gray = ImageEnhance.Contrast(gray).enhance(1.45)
        return gray.convert("RGB")

    if mode == "upscale_2x":
        work = work.filter(ImageFilter.UnsharpMask(radius=1.2, percent=130, threshold=2))
        return ImageEnhance.Contrast(work).enhance(1.2)

    # Mode 'auto': pertahankan warna asli + sedikit penajaman & kontras ringan
    work = work.filter(ImageFilter.UnsharpMask(radius=1.0, percent=110, threshold=3))
    return ImageEnhance.Contrast(work).enhance(1.12)


def compute_frame_diff(prev_img: Image.Image | None, curr_img: Image.Image) -> float:
    """Hitung rata-rata perbedaan piksel (0-255) untuk mendeteksi perubahan dialog."""
    if prev_img is None:
        return 255.0
    thumb_size = (96, 32)
    a = prev_img.convert("L").resize(thumb_size, Image.Resampling.BILINEAR)
    b = curr_img.convert("L").resize(thumb_size, Image.Resampling.BILINEAR)
    bytes_a = a.tobytes()
    bytes_b = b.tobytes()
    total = sum(abs(pa - pb) for pa, pb in zip(bytes_a, bytes_b))
    return total / len(bytes_a)
