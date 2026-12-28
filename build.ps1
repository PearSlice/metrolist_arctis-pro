# Builds dist/metrolist_arctis-pro.exe, which runs without Python or uv.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
uv run --no-project --python 3.13 --with hidapi --with pillow --with pyinstaller pyinstaller `
    --onefile --console --noconfirm --clean --log-level WARN --name metrolist_arctis-pro metrolist_arctis_pro.py
if ($LASTEXITCODE) { throw "The build failed." }
Get-Item dist/metrolist_arctis-pro.exe | Select-Object FullName, @{ n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } }
