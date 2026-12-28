# Builds dist/metrolist_arctis-pro.exe, which runs without Python or uv.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$with = '--no-project', '--python', '3.13', '--with', 'hidapi', '--with', 'pillow', '--with', 'pyinstaller'
New-Item build -ItemType Directory -Force | Out-Null
uv run @with python version_info.py build/version-info.txt
if ($LASTEXITCODE) { throw "The file details could not be written." }
uv run @with pyinstaller --onefile --console --noconfirm --clean --log-level WARN --version-file build/version-info.txt `
    --icon icon.ico --name metrolist_arctis-pro metrolist_arctis_pro.py
if ($LASTEXITCODE) { throw "The build failed." }
uv run @with python notices.py dist/third-party-notices.txt
if ($LASTEXITCODE) { throw "The license notices could not be written." }
Get-ChildItem dist | Select-Object Name, @{ n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } }
