<#
.SYNOPSIS
    Installs FileSortZip for the current Windows user (no admin rights needed).

.DESCRIPTION
    - Finds pythonw.exe (Python 3.8+ with tkinter)
    - Creates Desktop and Start Menu shortcuts
    - Adds "Open in FileSortZip" to the Explorer right-click menu
      (folders, folder background and files)

.PARAMETER NoDesktop
    Skip the Desktop shortcut.

.PARAMETER NoContextMenu
    Skip the right-click menu entries.

.PARAMETER ClassicMenu
    Windows 11 only: switch Explorer to the full classic right-click menu so the
    entry appears without clicking "Show more options". Affects every right-click
    menu for this user. Undo with uninstall.ps1 -RestoreMenu.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File install.ps1
    powershell -ExecutionPolicy Bypass -File install.ps1 -ClassicMenu
#>
param(
    [switch]$NoDesktop,
    [switch]$NoContextMenu,
    [switch]$ClassicMenu
)

$ErrorActionPreference = 'Stop'
$AppName = 'FileSortZip'
$Dir     = Split-Path -Parent $MyInvocation.MyCommand.Path
$Script  = Join-Path $Dir 'filesortzip.pyw'
$Icon    = Join-Path $Dir 'filesortzip.ico'

function Step($msg) { Write-Host "  > $msg" -ForegroundColor Cyan }
function Done($msg) { Write-Host "  OK $msg" -ForegroundColor Green }

Write-Host "`nInstalling $AppName from $Dir`n"

if (-not (Test-Path $Script)) { throw "filesortzip.pyw not found next to install.ps1" }

# ---------------------------------------------------------------- find pythonw
Step 'Looking for Python (pythonw.exe)'
$pythonw = $null

# 1. Python launcher knows the newest install
$py = Get-Command py.exe -ErrorAction SilentlyContinue
if ($py) {
    try {
        $exe = & $py.Source -3 -c "import sys; print(sys.executable)" 2>$null
        if ($exe) {
            $cand = Join-Path (Split-Path $exe) 'pythonw.exe'
            if (Test-Path $cand) { $pythonw = $cand }
        }
    } catch {}
}
# 2. pythonw on PATH (skip the Microsoft Store stub in WindowsApps)
if (-not $pythonw) {
    $cmd = Get-Command pythonw.exe -All -ErrorAction SilentlyContinue |
           Where-Object { $_.Source -notmatch 'WindowsApps' } | Select-Object -First 1
    if ($cmd) { $pythonw = $cmd.Source }
}
# 3. Common install folders
if (-not $pythonw) {
    $roots = @("$env:LOCALAPPDATA\Programs\Python", "$env:ProgramFiles", "${env:ProgramFiles(x86)}")
    $pythonw = Get-ChildItem $roots -Filter pythonw.exe -Recurse -Depth 2 -ErrorAction SilentlyContinue |
               Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $pythonw) {
    Write-Host "`n  Python was not found." -ForegroundColor Red
    Write-Host "  Install Python 3 from https://www.python.org/downloads/ (tick 'tcl/tk and IDLE'), then run this again.`n"
    exit 1
}
$python = Join-Path (Split-Path $pythonw) 'python.exe'
& $python -c "import tkinter" 2>$null
if ($LASTEXITCODE -ne 0) {
    throw "Python at $python has no tkinter. Re-run the Python installer and enable 'tcl/tk and IDLE'."
}
Done "Using $pythonw"

# ---------------------------------------------------------------- shortcuts
$shell = New-Object -ComObject WScript.Shell
function New-Shortcut($path) {
    $s = $shell.CreateShortcut($path)
    $s.TargetPath       = $pythonw
    $s.Arguments        = "`"$Script`""
    $s.WorkingDirectory = $Dir
    $s.IconLocation     = "$Icon,0"
    $s.Description      = 'Organize & zip files by extension'
    $s.Save()
}

$startMenu = Join-Path ([Environment]::GetFolderPath('Programs')) "$AppName.lnk"
New-Shortcut $startMenu
Done 'Start Menu shortcut'

if (-not $NoDesktop) {
    New-Shortcut (Join-Path ([Environment]::GetFolderPath('Desktop')) "$AppName.lnk")
    Done 'Desktop shortcut'
}

# ---------------------------------------------------------------- right-click menu
if (-not $NoContextMenu) {
    $entries = [ordered]@{
        'HKCU:\Software\Classes\Directory\shell'            = '%1'   # right-click a folder
        'HKCU:\Software\Classes\Directory\Background\shell' = '%V'   # right-click inside a folder
        'HKCU:\Software\Classes\*\shell'                    = '%1'   # right-click a file
    }
    foreach ($base in $entries.Keys) {
        $key = "$base\$AppName"
        New-Item -Path $key -Force | Out-Null
        Set-ItemProperty -LiteralPath $key -Name '(default)' -Value "Open in $AppName"
        Set-ItemProperty -LiteralPath $key -Name 'Icon'      -Value $Icon
        New-Item -Path "$key\command" -Force | Out-Null
        Set-ItemProperty -LiteralPath "$key\command" -Name '(default)' `
            -Value "`"$pythonw`" `"$Script`" `"$($entries[$base])`""
    }
    Done 'Right-click menu: "Open in FileSortZip"'
}

# ---------------------------------------------------------------- optional classic menu
if ($ClassicMenu) {
    $k = 'HKCU:\Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}\InprocServer32'
    New-Item -Path $k -Force | Out-Null
    Set-ItemProperty -LiteralPath $k -Name '(default)' -Value ''
    Done 'Classic right-click menu enabled (restarting Explorer)'
    Stop-Process -Name explorer -Force
}

Write-Host "`n$AppName is installed." -ForegroundColor Green
if (-not $NoContextMenu -and -not $ClassicMenu -and [Environment]::OSVersion.Version.Build -ge 22000) {
    Write-Host "Windows 11: the right-click entry is under 'Show more options' (or Shift + right-click)."
    Write-Host "Run install.ps1 -ClassicMenu to show it in the first menu."
}
Write-Host ''
