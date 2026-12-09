# Windows setup (PowerShell). Installs NOTHING system-wide: it makes a .venv folder here and puts the Python packages in it.
#   powershell -ExecutionPolicy Bypass -File setup.ps1
# What it runs (read this before you run it):
#   1. uv python install 3.12, then that Python's "-m venv .venv"   (if uv is installed; uv keeps its Python in its own folder)
#      or: py -3.12 -m venv .venv / python -m venv .venv   (if no uv: needs Python 3.10 to 3.13)
#   2. pip install -r requirements.txt      (numpy, pillow, opencv, faster-whisper, imageio-ffmpeg) into .venv
#   3. python editor\edit.py doctor         (checks ffmpeg, the face model and the fonts)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".venv\Scripts\python.exe"
$uv = Get-Command uv -ErrorAction SilentlyContinue
if (-not (Test-Path $py)) {
  if ($uv) {
    # uv fetches Python 3.12, and that Python makes the .venv itself: Windows Smart App Control blocks the launcher
    # that "uv venv" puts in .venv\Scripts, but lets the standard one through
    Write-Host "+ uv python install 3.12"; uv python install 3.12
    $base = (uv python find 3.12).Trim()
    Write-Host "+ $base -m venv .venv"; & $base -m venv .venv
  }
  else {
    # the py launcher picks the NEWEST Python by default (3.14 breaks the speech model), so ask for a version that works
    $made = $false
    if (Get-Command py -ErrorAction SilentlyContinue) {
      $ErrorActionPreference = "Continue"     # "py -3.12" writes an error when that version is missing: try the next
      foreach ($v in "3.12", "3.13", "3.11", "3.10") {
        & py -$v -c "pass" 2>$null
        if ($LASTEXITCODE -eq 0) { Write-Host "+ py -$v -m venv .venv"; & py -$v -m venv .venv; $made = $true; break }
      }
    }
    $ErrorActionPreference = "Stop"
    if (-not $made -and (Get-Command python -ErrorAction SilentlyContinue)) {
      & python -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)"
      if ($LASTEXITCODE -eq 0) { Write-Host "+ python -m venv .venv"; python -m venv .venv; $made = $true }
    }
    if (-not $made) {
      Write-Host "No usable Python (3.10 to 3.13) and no uv found. Install uv with this one line, open a new PowerShell, and run setup.ps1 again:"
      Write-Host '  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"'
      exit 1
    }
  }
}
try { & $py -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)" }
catch { Write-Host "Windows would not run .venv\Scripts\python.exe ($($_.Exception.Message)). Delete the .venv folder and run setup.ps1 again; if it is blocked again, move this folder into Documents and retry."; exit 1 }
if ($LASTEXITCODE -ne 0) { Write-Host "The Python in .venv is not 3.10-3.13. Delete .venv, install uv or Python 3.12, and run this again."; exit 1 }
if ($uv) { Write-Host "+ uv pip install --python $py -r requirements.txt"; uv pip install --python $py -r requirements.txt }
else { Write-Host "+ $py -m pip install -r requirements.txt"; & $py -m pip install -r requirements.txt }
Write-Host "+ $py editor\edit.py doctor"; & $py editor\edit.py doctor
