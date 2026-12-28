$ErrorActionPreference="Stop"
Set-Location -LiteralPath $PSScriptRoot
New-Item -ItemType Directory -Force .tmp | Out-Null
$env:TMP=$env:TEMP="$PWD\.tmp"
$env:PYINSTALLER_CONFIG_DIR="$PWD\.buildcache"
$python = ".\.venv\Scripts\python.exe"
$version = & $python -c "from batchrename import VERSION; print(VERSION)"
if ($LASTEXITCODE -or $version -notmatch '^\d+\.\d+\.\d+$') { throw "Invalid version" }
$dest = "dist\$version\BatchRename"
if (Test-Path -LiteralPath "$dest\data") {throw "Existing data in dist. Move the portable folder to preserve its history before building."}
$parts = $version.Replace(".", ",")
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($parts,0), prodvers=($parts,0), mask=0x3f, flags=0,
                    OS=0x40004, fileType=1, subtype=0, date=(0,0)),
  kids=[StringFileInfo([StringTable('080404B0', [
      StringStruct('FileDescription', 'BatchRename'),
      StringStruct('FileVersion', '$version'),
      StringStruct('OriginalFilename', 'BatchRename.exe'),
      StringStruct('ProductName', 'BatchRename'),
      StringStruct('ProductVersion', '$version')])]),
      VarFileInfo([VarStruct('Translation', [0x0804, 1200])])])
"@ | Set-Content -LiteralPath ".tmp\version.txt" -Encoding ascii
& $python -m PyInstaller --noconfirm --clean --onedir --windowed --name BatchRename --distpath "dist\$version" --version-file ".tmp\version.txt" --icon assets\BatchRename.ico --add-data "assets;assets" --exclude-module PIL.AvifImagePlugin --exclude-module PIL._avif --exclude-module pytest --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick --exclude-module PySide6.QtOpenGL main.py
if ($LASTEXITCODE) { throw "Build failed" }
Copy-Item -Recurse -LiteralPath "licenses" -Destination $dest
$pillowLicense = & $python -c "from importlib.metadata import distribution; print(next(p.locate() for p in distribution('Pillow').files if p.name == 'LICENSE' and 'licenses' in p.parts))"
if ($LASTEXITCODE) { throw "Missing Pillow license" }
Copy-Item -LiteralPath $pillowLicense -Destination "$dest\licenses\Pillow.txt"
foreach ($file in @("README.md","TEST_REPORT.md")) { if (Test-Path $file) { Copy-Item -LiteralPath $file -Destination $dest } }
