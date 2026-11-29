# Wood Wild Web one-off setup for Windows (SET-09, NFR-19).
# Needs internet ONCE; after this the app runs fully offline.
# Safe to run again: it skips what is already there, so re-run it after pulling new code.
#
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
#   $env:MODELS = "gemma3:4b"; powershell -ExecutionPolicy Bypass -File .\setup.ps1   # only some of the models

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$Models    = if ($env:MODELS) { $env:MODELS -split "[ ,]+" } else { @("qwen2.5:7b", "gemma3:4b") }   # Qwen 2.5 7B + Gemma 3 4B
$DataDir   = if ($env:WWW_DATA_DIR) { $env:WWW_DATA_DIR } else { Join-Path $env:APPDATA "WoodWildWeb" }
$VoicesDir = Join-Path $DataDir "voices"
$PiperBase = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en"
$FontUrl   = "https://github.com/antijingoist/opendyslexic/raw/master/compiled"

Write-Host "Wood Wild Web setup" -ForegroundColor Green

# 1. Python environment -------------------------------------------------------
$PyExe = $null
$PyArgs = @()
if (Get-Command py -ErrorAction SilentlyContinue) { $PyExe = "py"; $PyArgs = @("-3") }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $PyExe = "python" }
if (-not $PyExe) {
    Write-Host "Python 3.10+ is not installed. Get it from https://www.python.org/downloads/windows/" -ForegroundColor Red
    Write-Host "(tick 'Add python.exe to PATH' and keep 'tcl/tk and IDLE' selected), then run this again."
    exit 1
}
if (-not (Test-Path ".venv")) {
    & $PyExe @PyArgs -m venv .venv
}
$VenvPy = ".\.venv\Scripts\python.exe"
& $VenvPy -m pip install --upgrade pip | Out-Null
# plain pygame has no audio on Python 3.14 and clashes with pygame-ce, so remove it if present
try { & $VenvPy -m pip uninstall -y pygame *> $null } catch { }  # not installed is fine
& $VenvPy -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Write-Host "Some Python packages failed to install (see the messages above). Check your internet connection and run this again." -ForegroundColor Red
    exit 1
}
& $VenvPy -c "import tkinter" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "This Python has no Tkinter. Reinstall Python from python.org with 'tcl/tk and IDLE' ticked." -ForegroundColor Red
    exit 1
}
# Removing plain pygame also deletes files pygame-ce shares with it: if pygame won't load, reinstall pygame-ce
& $VenvPy -c "import pygame.mixer" 2>$null
if ($LASTEXITCODE -ne 0) {
    & $VenvPy -m pip install --force-reinstall --no-deps "pygame-ce>=2.5" | Out-Null
}
# Make sure every package the app imports is really there (catches a missed requirement early).
# Windows Smart App Control can block a newly downloaded DLL the very first time it loads, so try twice.
$Check = "import customtkinter, pptx, pypdf, pypdfium2, docx, ollama, zeroconf, PIL, tkinterdnd2, pygame.mixer"
& $VenvPy -c $Check 2>$null
if ($LASTEXITCODE -ne 0) { Start-Sleep -Seconds 3; & $VenvPy -c $Check 2>$null }
if ($LASTEXITCODE -ne 0) {
    Write-Host "A Python package is missing after install. Run: .\.venv\Scripts\python.exe -m pip install -r requirements.txt" -ForegroundColor Red
    exit 1
}
Write-Host "OK  Python packages installed" -ForegroundColor Green

# 2. Ollama + models ----------------------------------------------------------
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                    [Environment]::GetEnvironmentVariable("Path", "User")
    } else {
        Write-Host "Ollama is not installed. Download it from https://ollama.com/download/windows and run this again." -ForegroundColor Yellow
        Write-Host "(Without it the app still works, using its offline summariser and question generator.)"
    }
}
if (Get-Command ollama -ErrorAction SilentlyContinue) {
    try { Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2 | Out-Null }
    catch { Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden; Start-Sleep -Seconds 4 }
    foreach ($Model in $Models) {
        ollama pull $Model
        if ($LASTEXITCODE -eq 0) { Write-Host "OK  Model $Model ready" -ForegroundColor Green }
        else { Write-Host "Couldn't download $Model. Run this script again later to retry." -ForegroundColor Yellow }
    }
    Write-Host "    The Ollama app starts at sign-in (tray icon); Wood Wild Web also starts it if it's stopped."
}

# 3. Piper voices (UK + US) ---------------------------------------------------
New-Item -ItemType Directory -Force -Path $VoicesDir | Out-Null
function Get-Voice($Lang, $Name, $Quality) {
    $Id = "$Lang-$Name-$Quality"
    foreach ($Ext in @("onnx", "onnx.json")) {
        $Out = Join-Path $VoicesDir "$Id.$Ext"
        if (-not (Test-Path $Out) -or (Get-Item $Out).Length -eq 0) {
            Invoke-WebRequest -Uri "$PiperBase/$Lang/$Name/$Quality/$Id.$Ext" -OutFile $Out -UseBasicParsing
        }
    }
    Write-Host "OK  Voice $Id" -ForegroundColor Green
}
Get-Voice "en_GB" "alba" "medium"
Get-Voice "en_US" "lessac" "medium"

# 4. OpenDyslexic font, bundled locally (SET-08) -------------------------------
New-Item -ItemType Directory -Force -Path "assets\fonts" | Out-Null
foreach ($F in @("OpenDyslexic-Regular.otf", "OpenDyslexic-Bold.otf")) {
    $Out = Join-Path "assets\fonts" $F
    if (-not (Test-Path $Out)) {
        try { Invoke-WebRequest -Uri "$FontUrl/$F" -OutFile $Out -UseBasicParsing }
        catch { Write-Host "Couldn't fetch $F (optional)" -ForegroundColor Yellow }
    }
}

# 5. Demo decks ---------------------------------------------------------------
& $VenvPy assets\demo_decks\make_demo.py

Write-Host ""
Write-Host "All set. Turn Wi-Fi off if you like, then run:" -ForegroundColor Green
Write-Host "   .\.venv\Scripts\python.exe main.py"
