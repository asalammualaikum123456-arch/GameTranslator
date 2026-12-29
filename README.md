# GameTranslateID — Aplikasi Penerjemah Game PC/Laptop ke Bahasa Indonesia

Aplikasi desktop Windows untuk menerjemahkan teks dialog, subtitle, dan menu game secara real-time ke **Bahasa Indonesia** menggunakan OCR layar + overlay mengambang.

## Cara Menjalankan
- Klik dua kali `Run_GameTranslateID.vbs` (tanpa jendela terminal) atau `Run_GameTranslateID.bat`, atau jalankan:
  ```powershell
  python main.py
  ```

## Instalasi di Laptop Windows
Unduh `GameTranslator-Setup-V1.0.5.exe` dari GitHub Releases, jalankan installer, lalu pilih pintasan Start Menu atau Desktop untuk membuka aplikasi. Instalasi dan penyimpanan konfigurasi tidak memerlukan source code atau hak administrator.

## Cara Pakai Saat Bermain Game
1. Untuk hasil paling stabil, gunakan mode tampilan game **Borderless Windowed** atau **Windowed**. Overlay dipaksa tetap di lapisan atas Windows setiap 0.5 detik.
2. Tekan **`F10`** (atau klik **Pilih Area**) lalu tarik kotak di sekitar area subtitle / kotak dialog game.
3. Setelah memilih zona, jendela aplikasi otomatis disembunyikan dan Auto-Translate langsung aktif. Overlay menutup tepat zona teks yang dipilih di dalam game, terkunci, tembus klik, dan memperbarui terjemahan saat dialog/subtitle berubah. Tekan **`F11`** untuk membuka aplikasi kembali atau mengunci overlay; tekan **`F9`** untuk menghentikan/melanjutkan mode auto.
4. Gunakan salah satu mode terjemahan:
   - **`F8`**: Tangkap & terjemahkan satu kali secara manual.
   - **`F9`**: Mode **Auto-Translate** — otomatis mendeteksi perubahan dialog pada layar dan langsung menerjemahkannya.
   - **Auto-Translate Clipboard**: Centang opsi ini jika game memungkinkan copy teks.

## Fitur Utama
- **Windows OCR Bawaan**: Cepat dan gratis tanpa perlu install aplikasi tambahan.
- **Dukungan Vision AI & Tesseract**: Untuk game dengan font bergaya unik atau bahasa Jepang/Mandarin/Korea jika paket bahasa Windows belum terpasang.
- **Multi-Engine Terjemahan**: Google Translate (gratis langsung pakai), MyMemory, LibreTranslate, Gemini AI, dan OpenAI-compatible API.
- **Filter Gambar Game**: Optimasi kontras untuk teks putih di latar gelap (`Teks Terang / Latar Gelap`), pembesaran 2x untuk font kecil, dan lain-lain.
- **Profil Game & Kamus Istilah (Glossary)**: Simpan posisi area per game dan pertahankan istilah game seperti `HP`, `MP`, `EXP`, atau nama karakter.
- **Anti-Loop Capture**: Overlay otomatis disembunyikan dari tangkapan OCR Windows 10/11 agar tidak menerjemahkan ulang teks overlay sendiri.
