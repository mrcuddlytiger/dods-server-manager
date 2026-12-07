# Build the packaged app and, if Inno Setup is installed, the setup.exe.
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

uv sync
uv run pyinstaller packaging/dodsm.spec --noconfirm --distpath packaging/dist --workpath packaging/build
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
Write-Host "App folder: packaging\dist\dodsm  (run dodsm.exe)"

$version = (uv run python -c "import dodsm; print(dodsm.__version__)").Trim()
$candidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
)
$iscc = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    Write-Host "Inno Setup 6 not found, so no setup.exe was made. Install it (winget install JRSoftware.InnoSetup) and run this again."
    exit 0
}
& $iscc "/DAppVersion=$version" "packaging\installer.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
Write-Host "Installer: packaging\dist-installer\DoDS-Server-Manager-Setup-$version.exe"
