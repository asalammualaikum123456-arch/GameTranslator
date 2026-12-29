$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$iscc = "C:\Users\Asus\AppData\Local\Programs\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) {
    throw "Inno Setup tidak ditemukan. Jalankan installer Inno Setup terlebih dahulu."
}

py -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name GameTranslateID `
    --add-data "app\winrt_ocr_worker.ps1;app" `
    --add-data "data;data" `
    main.py

& $iscc "installer\GameTranslator.iss"
