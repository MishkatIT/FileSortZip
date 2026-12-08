<#
.SYNOPSIS
    Builds dist\FileSortZip.exe (single file, no console, own name and icon).

.DESCRIPTION
    Creates a private build environment in build\venv, installs PyInstaller there,
    and packs filesortzip.pyw + filesortzip.ico into one Windows program.
    Your normal Python installation is not changed.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

$py = Get-Command py.exe -ErrorAction SilentlyContinue
$python = if ($py) { & $py.Source -3 -c "import sys; print(sys.executable)" } else { (Get-Command python.exe).Source }

if (-not (Test-Path 'build\venv\Scripts\python.exe')) {
    Write-Host 'Creating build environment (build\venv)...'
    & $python -m venv build\venv
}
$venv = Join-Path $Root 'build\venv\Scripts\python.exe'
& $venv -m pip install --quiet --disable-pip-version-check --upgrade pyinstaller

Write-Host 'Building FileSortZip.exe...'
& $venv -m PyInstaller `
    --noconfirm --clean --onefile --windowed `
    --name FileSortZip `
    --icon "$Root\filesortzip.ico" `
    --add-data "$Root\filesortzip.ico;." `
    --version-file "$Root\packaging\version_info.txt" `
    --distpath "$Root\dist" --workpath "$Root\build\pyinstaller" --specpath "$Root\build" `
    "$Root\filesortzip.pyw"
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }

$exe = Join-Path $Root 'dist\FileSortZip.exe'
Write-Host "`nBuilt $exe ($([math]::Round((Get-Item $exe).Length / 1MB, 1)) MB)" -ForegroundColor Green
