# Compila Hell Tunes para Windows y deja un ZIP listo para compartir.
#
# Uso (desde la carpeta del proyecto):
#     powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
#
# Requiere: Python 3.12, pygame, numpy y pyinstaller.
# Genera:   dist\HellTunes\HellTunes.exe
#           dist\HellTunes-Windows.zip

$ErrorActionPreference = "Stop"
$env:PYTHONIOENCODING = "utf-8"
Set-Location $PSScriptRoot

Write-Host "[build] Comprobando codigo y pruebas..."
python -m compileall -q .
if ($LASTEXITCODE -ne 0) { throw "compileall fallo" }
python test_smoke.py
if ($LASTEXITCODE -ne 0) { throw "test_smoke.py fallo" }

Write-Host "[build] Limpiando restos anteriores..."
foreach ($path in @("build\HellTunes", "dist\HellTunes", "dist\HellTunes-Windows.zip")) {
    if (Test-Path $path) { Remove-Item -Recurse -Force $path }
}

Write-Host "[build] Empaquetando con PyInstaller..."
python -m PyInstaller --noconfirm --clean HellTunes.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller fallo" }

Copy-Item "COMO_JUGAR.txt" "dist\HellTunes\COMO_JUGAR.txt" -Force

Write-Host "[build] Creando ZIP..."
python -c "import shutil; shutil.make_archive('dist/HellTunes-Windows', 'zip', 'dist', 'HellTunes')"
if ($LASTEXITCODE -ne 0) { throw "No se pudo crear el ZIP" }

$exe = Get-Item "dist\HellTunes\HellTunes.exe"
$zip = Get-Item "dist\HellTunes-Windows.zip"
Write-Host ""
Write-Host "[build] Listo:"
Write-Host ("         {0}  ({1:N1} MB)" -f $exe.FullName, ($exe.Length / 1MB))
Write-Host ("         {0}  ({1:N1} MB)" -f $zip.FullName, ($zip.Length / 1MB))
