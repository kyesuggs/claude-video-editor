# Windows setup (PowerShell). Installs NOTHING system-wide: it makes a .venv folder here and puts the Python packages in it.
#   powershell -ExecutionPolicy Bypass -File setup.ps1
# What it runs (read this before you run it):
#   1. uv venv --python 3.12 .venv          (if uv is installed; uv fetches its own Python 3.12)
#      or: py -3.12 -m venv .venv / python -m venv .venv   (if no uv: needs Python 3.10 to 3.13)
#   2. pip install -r requirements.txt      (numpy, pillow, opencv, faster-whisper, imageio-ffmpeg) into .venv
#   3. python editor\edit.py doctor         (checks ffmpeg, the face model and the fonts)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".venv\Scripts\python.exe"
$uv = Get-Command uv -ErrorAction SilentlyContinue
if (-not (Test-Path $py)) {
  if ($uv) { Write-Host "+ uv venv --python 3.12 .venv"; uv venv --python 3.12 .venv }
  elseif (Get-Command py -ErrorAction SilentlyContinue) { Write-Host "+ py -3 -m venv .venv"; py -3 -m venv .venv }
  elseif (Get-Command python -ErrorAction SilentlyContinue) { Write-Host "+ python -m venv .venv"; python -m venv .venv }
  else { Write-Host "No Python and no uv found. Install uv (https://docs.astral.sh/uv/) or Python 3.12, then run this again."; exit 1 }
}
& $py -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)"
if ($LASTEXITCODE -ne 0) { Write-Host "The Python in .venv is not 3.10-3.13. Delete .venv, install uv or Python 3.12, and run this again."; exit 1 }
if ($uv) { Write-Host "+ uv pip install --python $py -r requirements.txt"; uv pip install --python $py -r requirements.txt }
else { Write-Host "+ $py -m pip install -r requirements.txt"; & $py -m pip install -r requirements.txt }
Write-Host "+ $py editor\edit.py doctor"; & $py editor\edit.py doctor
