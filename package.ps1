# Build MagicPlanet.exe and package it into a distributable zip.
# Run from the magicplanet/ project folder.
#
# Usage:
#   .\package.ps1          # build then zip
#   .\package.ps1 -Clean   # clean build artifacts first

param([switch]$Clean)

$ErrorActionPreference = 'Stop'

# Build the exe
$buildArgs = if ($Clean) { @('-Clean') } else { @() }
& .\build_exe.ps1 @buildArgs

# Inject installer scripts into the dist folder
$distDir = ".\dist\MagicPlanet"
Copy-Item ".\install.ps1" -Destination $distDir -Force
Copy-Item ".\install.cmd" -Destination $distDir -Force

# Zip the entire dist\MagicPlanet folder (preserves the top-level folder name)
$zipPath = ".\dist\MagicPlanet-setup.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Compress-Archive -Path $distDir -DestinationPath $zipPath

$sizeMB = [math]::Round((Get-Item $zipPath).Length / 1MB, 1)
Write-Host ""
Write-Host "Package ready: $zipPath  ($sizeMB MB)"
Write-Host "Distribute the zip. Recipients extract it and double-click install.cmd"
