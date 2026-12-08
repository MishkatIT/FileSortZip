<#
.SYNOPSIS
    Removes FileSortZip shortcuts and right-click menu entries for the current user.

.PARAMETER RestoreMenu
    Windows 11 only: also switch back to the normal Windows 11 right-click menu
    (undoes install.ps1 -ClassicMenu).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File uninstall.ps1
    powershell -ExecutionPolicy Bypass -File uninstall.ps1 -RestoreMenu
#>
param([switch]$RestoreMenu)

$AppName = 'FileSortZip'
Write-Host "`nRemoving $AppName`n"

foreach ($lnk in @(
    (Join-Path ([Environment]::GetFolderPath('Programs')) "$AppName.lnk"),
    (Join-Path ([Environment]::GetFolderPath('Desktop'))  "$AppName.lnk"))) {
    if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Host "  OK removed $lnk" -ForegroundColor Green }
}

foreach ($base in 'HKCU:\Software\Classes\Directory\shell',
                  'HKCU:\Software\Classes\Directory\Background\shell',
                  'HKCU:\Software\Classes\DesktopBackground\shell',
                  'HKCU:\Software\Classes\*\shell') {
    $key = "$base\$AppName"
    if (Test-Path -LiteralPath $key) {
        Remove-Item -LiteralPath $key -Recurse -Force
        Write-Host "  OK removed right-click entry ($base)" -ForegroundColor Green
    }
}

if ($RestoreMenu) {
    $k = 'HKCU:\Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}'
    if (Test-Path -LiteralPath $k) {
        Remove-Item -LiteralPath $k -Recurse -Force
        Write-Host '  OK Windows 11 right-click menu restored (restarting Explorer)' -ForegroundColor Green
        Stop-Process -Name explorer -Force
    }
}

Write-Host "`nDone. The FileSortZip folder itself was left in place - delete it if you no longer need it.`n"
