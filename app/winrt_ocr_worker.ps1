$ErrorActionPreference = "Stop"
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.DataWriter, Windows.Storage.Streams, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapPixelFormat, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime] | Out-Null

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and
    $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await-WinRT {
    param($WinRtTask, [Type]$ResultType)
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    return $netTask.GetAwaiter().GetResult()
}

$engineCache = @{}

function Get-OcrEngineForTag {
    param([string]$LangTag)
    $key = if ([string]::IsNullOrWhiteSpace($LangTag) -or $LangTag -eq "auto") { "__auto__" } else { $LangTag }
    if ($engineCache.ContainsKey($key)) {
        return $engineCache[$key]
    }
    $engine = $null
    if ($key -eq "__auto__") {
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
        if ($null -eq $engine) {
            $avail = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
            if ($avail.Count -gt 0) {
                $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($avail[0])
            }
        }
    } else {
        $langObj = [Windows.Globalization.Language]::new($key)
        if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($langObj)) {
            $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langObj)
        }
    }
    if ($null -ne $engine) {
        $engineCache[$key] = $engine
    }
    return $engine
}

function Invoke-OcrFile {
    param([string]$ImagePath, [string]$LangTag)
    if (-not (Test-Path -LiteralPath $ImagePath)) {
        return @{ ok = $false; error = "File gambar tidak ditemukan: $ImagePath" }
    }
    $engine = Get-OcrEngineForTag -LangTag $LangTag
    if ($null -eq $engine) {
        return @{ ok = $false; error = "Bahasa Windows OCR '$LangTag' tidak tersedia di PC ini." }
    }

    $stream = $null
    $writer = $null
    $bitmap = $null
    $ocrBitmap = $null
    try {
        $fullPath = [System.IO.Path]::GetFullPath($ImagePath)
        $bytes = [System.IO.File]::ReadAllBytes($fullPath)
        $stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
        $writer = [Windows.Storage.Streams.DataWriter]::new($stream)
        $writer.WriteBytes($bytes)
        $null = Await-WinRT ($writer.StoreAsync()) ([uint32])
        $null = Await-WinRT ($writer.FlushAsync()) ([bool])
        $writer.DetachStream() | Out-Null
        $stream.Seek(0)
        $decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        if ($bitmap.BitmapPixelFormat -ne [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8) {
            $ocrBitmap = [Windows.Graphics.Imaging.SoftwareBitmap]::Convert($bitmap, [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8)
        } else {
            $ocrBitmap = $bitmap
        }
        $ocrResult = Await-WinRT ($engine.RecognizeAsync($ocrBitmap)) ([Windows.Media.Ocr.OcrResult])

        $lines = @()
        foreach ($line in $ocrResult.Lines) {
            $lines += $line.Text
        }
        return @{
            ok = $true
            text = $ocrResult.Text
            lines = $lines
            lang = $engine.RecognizerLanguage.LanguageTag
        }
    }
    finally {
        if ($null -ne $ocrBitmap -and -not [object]::ReferenceEquals($ocrBitmap, $bitmap)) { $ocrBitmap.Dispose() }
        if ($null -ne $bitmap) { $bitmap.Dispose() }
        if ($null -ne $writer) { $writer.Dispose() }
        if ($null -ne $stream) { $stream.Dispose() }
    }
}

Write-Output '{"ready":true}'

while ($true) {
    $line = [Console]::In.ReadLine()
    if ($null -eq $line) { break }
    $trimmed = $line.Trim()
    if ($trimmed -eq "") { continue }

    try {
        $req = $trimmed | ConvertFrom-Json
        $cmd = $req.cmd
        if ($cmd -eq "quit") {
            break
        }
        elseif ($cmd -eq "langs") {
            $langs = @()
            foreach ($l in [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages) {
                $langs += @{ tag = $l.LanguageTag; name = $l.DisplayName }
            }
            $resp = @{ ok = $true; languages = $langs } | ConvertTo-Json -Compress -Depth 4
            [Console]::Out.WriteLine($resp)
        }
        elseif ($cmd -eq "ocr") {
            $res = Invoke-OcrFile -ImagePath ([string]$req.path) -LangTag ([string]$req.lang)
            $resp = $res | ConvertTo-Json -Compress -Depth 4
            [Console]::Out.WriteLine($resp)
        }
        else {
            $resp = @{ ok = $false; error = "Perintah tidak dikenal: $cmd" } | ConvertTo-Json -Compress
            [Console]::Out.WriteLine($resp)
        }
    }
    catch {
        $baseErr = $_.Exception.GetBaseException().Message
        $errResp = @{ ok = $false; error = $baseErr } | ConvertTo-Json -Compress
        [Console]::Out.WriteLine($errResp)
    }
}
