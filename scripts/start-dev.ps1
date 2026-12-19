$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
if (!(Test-Path .venv/Scripts/python.exe)) {
  py -3.12 -m venv .venv
  if ($LASTEXITCODE) { throw "Install Python 3.12" }
  .venv/Scripts/python.exe -m pip install -r backend/requirements.txt
  if ($LASTEXITCODE) { throw "Dependency installation failed" }
}
.venv/Scripts/python.exe -m scripts.local
