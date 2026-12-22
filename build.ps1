# SingMod-Patcher bauen (Release-Repository): src/ + data/singmod_patch.zip -> dist/SingMod-Patcher-v<VERSION>.exe
# Braucht Python 3.12 mit cryptography und pyinstaller.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$ver = (Get-Content VERSION -Raw).Trim()
python -m PyInstaller --noconfirm --onefile --console --name "SingMod-Patcher-v$ver" `
  --distpath dist --workpath build --specpath build --paths src `
  --add-data "$PSScriptRoot\data\singmod_patch.zip;." --exclude-module numpy --exclude-module PIL `
  src/singmod_patcher.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller fehlgeschlagen' }
Copy-Item LIESMICH.txt dist/ -Force
Get-ChildItem dist
