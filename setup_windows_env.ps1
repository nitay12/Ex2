<#
.SYNOPSIS
    Downloads standalone Windows binaries for FFmpeg and Tesseract-OCR (including heb.traineddata)
    into ./bin/ and adds them to PATH / TESSDATA_PREFIX for local execution.
#>
[CmdletBinding()]
param(
    [switch]$Force
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$RepoRoot = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
$BinRoot = Join-Path $RepoRoot "bin"
$FfmpegDir = Join-Path $BinRoot "ffmpeg"
$TessDir = Join-Path $BinRoot "tesseract"
$TessDataDir = Join-Path $TessDir "tessdata"
$TmpDir = Join-Path $env:TEMP ("nochach_setup_" + [guid]::NewGuid().ToString("N").Substring(0, 8))

New-Item -ItemType Directory -Force -Path $FfmpegDir, $TessDir, $TessDataDir, $TmpDir | Out-Null

function Add-ToEnvPath {
    param([string]$DirPath)
    if (!(Test-Path $DirPath)) { return }
    $currentParts = ($env:PATH -split ";") | Where-Object { $_ }
    if ($currentParts -notcontains $DirPath) {
        $env:PATH = "$DirPath;$env:PATH"
    }
    try {
        $userPath = [Environment]::GetEnvironmentVariable("PATH", "User")
        $userParts = if ($userPath) { ($userPath -split ";") | Where-Object { $_ } } else { @() }
        if ($userParts -notcontains $DirPath) {
            $newUserPath = (@($DirPath) + $userParts) -join ";"
            [Environment]::SetEnvironmentVariable("PATH", $newUserPath, "User")
        }
    } catch {
        Write-Warning "Could not persist PATH to User registry: $($_.Exception.Message)"
    }
}

try {
    # ------------------------------------------------------------------ 1. FFmpeg
    $ffmpegExe = Join-Path $FfmpegDir "ffmpeg.exe"
    $ffprobeExe = Join-Path $FfmpegDir "ffprobe.exe"
    if ($Force -or !(Test-Path $ffmpegExe) -or !(Test-Path $ffprobeExe)) {
        Write-Host "[1/3] Downloading standalone FFmpeg for Windows..." -ForegroundColor Cyan
        $ffmpegZip = Join-Path $TmpDir "ffmpeg-release-essentials.zip"
        $ffmpegExtract = Join-Path $TmpDir "ffmpeg_out"
        Invoke-WebRequest -Uri "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -OutFile $ffmpegZip -UseBasicParsing
        Expand-Archive -Path $ffmpegZip -DestinationPath $ffmpegExtract -Force

        $foundBin = Get-ChildItem -Path $ffmpegExtract -Recurse -Filter "ffmpeg.exe" | Select-Object -First 1
        if (!$foundBin) { throw "ffmpeg.exe not found inside extracted archive." }
        Get-ChildItem -Path $foundBin.DirectoryName -Filter "*.exe" | ForEach-Object {
            Copy-Item -Path $_.FullName -Destination (Join-Path $FfmpegDir $_.Name) -Force
        }
        Write-Host "      Installed FFmpeg into $FfmpegDir" -ForegroundColor Green
    } else {
        Write-Host "[1/3] FFmpeg already present in $FfmpegDir" -ForegroundColor DarkGreen
    }

    # ----------------------------------------------------------- 2. Tesseract OCR
    $tessExe = Join-Path $TessDir "tesseract.exe"
    if ($Force -or !(Test-Path $tessExe)) {
        Write-Host "[2/3] Fetching latest UB-Mannheim Tesseract-OCR release..." -ForegroundColor Cyan
        $tessUrl = "https://github.com/UB-Mannheim/tesseract/releases/download/v5.5.0.20241111/tesseract-ocr-w64-setup-5.5.0.20241111.exe"
        try {
            $release = Invoke-RestMethod -Uri "https://api.github.com/repos/UB-Mannheim/tesseract/releases/latest" -Headers @{ "User-Agent" = "nochach-setup" } -UseBasicParsing
            $asset = $release.assets | Where-Object { $_.name -match "^tesseract-ocr-w64-setup-.*\.exe$" } | Select-Object -First 1
            if ($asset -and $asset.browser_download_url) { $tessUrl = $asset.browser_download_url }
        } catch {
            Write-Warning "GitHub API lookup skipped ($($_.Exception.Message)); using fallback release URL."
        }

        $tessInst = Join-Path $TmpDir "tesseract-setup.exe"
        Invoke-WebRequest -Uri $tessUrl -OutFile $tessInst -UseBasicParsing

        $sevenZip = $null
        foreach ($candidate in @(
            (Get-Command "7z.exe" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
            "C:\Program Files\7-Zip\7z.exe",
            "C:\Program Files (x86)\7-Zip\7z.exe"
        )) {
            if ($candidate -and (Test-Path $candidate)) { $sevenZip = $candidate; break }
        }

        if ($sevenZip) {
            Write-Host "      Extracting portable Tesseract files with 7-Zip (no admin needed)..." -ForegroundColor Cyan
            & $sevenZip x $tessInst "-o$TessDir" -y | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "7-Zip failed to extract $tessInst (exit $LASTEXITCODE)" }
            $pluginsDir = Join-Path $TessDir '$PLUGINSDIR'
            if (Test-Path $pluginsDir) { Remove-Item -Recurse -Force $pluginsDir }
        } else {
            Write-Host "      Running silent NSIS extraction to $TessDir..." -ForegroundColor Cyan
            # Note NSIS requires /S uppercase, /D= unquoted as final argument.
            $proc = Start-Process -FilePath $tessInst -ArgumentList "/S /D=$TessDir" -Wait -PassThru
            if ($proc.ExitCode -ne 0) { throw "Tesseract installer exited with code $($proc.ExitCode)" }
        }

        if (!(Test-Path $tessExe)) {
            throw "tesseract.exe was not found in $TessDir after extraction."
        }
        Write-Host "      Installed Tesseract into $TessDir" -ForegroundColor Green
    } else {
        Write-Host "[2/3] Tesseract already present in $TessDir" -ForegroundColor DarkGreen
    }

    # ---------------------------------------------- 3. Hebrew & English Tessdata
    Write-Host "[3/3] Ensuring Hebrew (heb.traineddata) and English (eng.traineddata) models..." -ForegroundColor Cyan
    foreach ($lang in @("heb", "eng")) {
        $dest = Join-Path $TessDataDir "$lang.traineddata"
        if ($Force -or !(Test-Path $dest)) {
            $url = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/$lang.traineddata"
            Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
            Write-Host "      Downloaded $lang.traineddata" -ForegroundColor Green
        }
    }

    # ------------------------------------------------- 4. Wire PATH & Verify
    Add-ToEnvPath -DirPath $FfmpegDir
    Add-ToEnvPath -DirPath $TessDir
    $env:TESSDATA_PREFIX = $TessDataDir
    try {
        [Environment]::SetEnvironmentVariable("TESSDATA_PREFIX", $TessDataDir, "User")
    } catch {
        Write-Warning "Could not persist TESSDATA_PREFIX: $($_.Exception.Message)"
    }

    Write-Host ""
    Write-Host "Environment ready! Verifying installed binaries:" -ForegroundColor Green
    & $ffmpegExe -version | Select-Object -First 1
    & $tessExe --version | Select-Object -First 1
    $langs = & $tessExe --list-langs 2>&1
    Write-Host "Tesseract languages: $(($langs | Select-Object -Skip 1) -join ', ')"
} finally {
    if (Test-Path $TmpDir) {
        Remove-Item -Recurse -Force $TmpDir -ErrorAction SilentlyContinue
    }
}
