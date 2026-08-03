# MagicPlanet per-user installer — no admin required.
# Installs to %LOCALAPPDATA%\MagicPlanet\ and creates Start Menu + Desktop shortcuts.

$ErrorActionPreference = 'Stop'

$appName    = "MagicPlanet"
$installDir = "$env:LOCALAPPDATA\$appName"
$exePath    = "$installDir\$appName.exe"

Write-Host "Installing $appName to $installDir ..."

# Copy app files (overwrite any existing install)
if (Test-Path $installDir) { Remove-Item $installDir -Recurse -Force }
Copy-Item $PSScriptRoot -Destination $installDir -Recurse -Force

# Remove the installer scripts from the installed copy — not needed there
foreach ($f in @("install.ps1", "install.cmd")) {
    $p = "$installDir\$f"
    if (Test-Path $p) { Remove-Item $p -Force }
}

$wsh = New-Object -ComObject WScript.Shell

# Start Menu shortcut
$startMenu = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs"
$lnk = $wsh.CreateShortcut("$startMenu\$appName.lnk")
$lnk.TargetPath       = $exePath
$lnk.WorkingDirectory = $installDir
$lnk.Description      = "MagicPlanet Projection Converter"
$lnk.Save()

# Desktop shortcut
$lnk2 = $wsh.CreateShortcut("$([Environment]::GetFolderPath('Desktop'))\$appName.lnk")
$lnk2.TargetPath       = $exePath
$lnk2.WorkingDirectory = $installDir
$lnk2.Description      = "MagicPlanet Projection Converter"
$lnk2.Save()

Write-Host ""
Write-Host "Done.  MagicPlanet installed to $installDir"
Write-Host "Shortcuts created on Desktop and in Start Menu."
Write-Host "To uninstall: delete $installDir and the two shortcuts."
