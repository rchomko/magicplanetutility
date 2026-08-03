# Build a one-folder MagicPlanet.exe using PyInstaller.
# Run from the magicplanet/ project folder.
#
# Usage:
#   .\build_exe.ps1                # build to .\dist\MagicPlanet\
#   .\build_exe.ps1 -OneFile       # single-exe bundle (slower startup)
#
# After build, dist\MagicPlanet\MagicPlanet.exe is fully standalone.

param(
    [switch]$OneFile,
    [switch]$Clean
)

$ErrorActionPreference = 'Stop'

# Ensure PyInstaller is available.
python -m pip install --upgrade pyinstaller | Out-Null

if ($Clean -and (Test-Path .\build)) { Remove-Item .\build -Recurse -Force }
if ($Clean -and (Test-Path .\dist))  { Remove-Item .\dist  -Recurse -Force }

# Locate a bundled ffmpeg.exe (one level up — same as runtime search).
$ffmpegSrc = Join-Path (Resolve-Path ..).Path 'ffmpeg.exe'
$addDataArgs = @()
if (Test-Path $ffmpegSrc) {
    # PyInstaller --add-binary uses ";" as separator on Windows.
    $addDataArgs += '--add-binary'
    $addDataArgs += "$ffmpegSrc;."
    $ffprobeSrc = Join-Path (Resolve-Path ..).Path 'ffprobe.exe'
    if (Test-Path $ffprobeSrc) {
        $addDataArgs += '--add-binary'
        $addDataArgs += "$ffprobeSrc;."
    }
    Write-Host "Bundling ffmpeg from $ffmpegSrc"
} else {
    Write-Warning "ffmpeg.exe not found next to project; users must provide MAGICPLANET_FFMPEG."
}

if (Test-Path .\examples) {
    $addDataArgs += '--add-data'
    $addDataArgs += "examples;examples"
    Write-Host "Bundling examples/ folder"
}

$mode = if ($OneFile) { '--onefile' } else { '--onedir' }

python -m PyInstaller `
    --name MagicPlanet `
    --windowed `
    $mode `
    --noconfirm `
    @addDataArgs `
    --collect-submodules PySide6 `
    launcher.py

Write-Host ""
Write-Host "Build complete. Run: .\dist\MagicPlanet\MagicPlanet.exe"
