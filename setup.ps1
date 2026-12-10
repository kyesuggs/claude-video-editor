# Windows setup (PowerShell). Installs NOTHING system-wide: it makes a .venv folder here and puts the Python packages in it.
#   powershell -ExecutionPolicy Bypass -File setup.ps1
#   powershell -ExecutionPolicy Bypass -File setup.ps1 -InstallUv   (only after the person said yes to installing uv)
# What it runs (read this before you run it):
#   1. uv python install 3.12, then that Python's "-m venv .venv"   (if uv is installed; uv keeps its Python in its own folder)
#      or: py -3.12 -m venv .venv / python -m venv .venv   (if no uv: needs Python 3.10 to 3.13)
#      If neither is there: without -InstallUv it stops and says so; with -InstallUv it installs uv for this user only
#      (irm https://astral.sh/uv/install.ps1 | iex, nothing system-wide) and carries on with step 1.
#   2. pip install -r requirements.txt      (numpy, pillow, opencv, faster-whisper, imageio-ffmpeg) into .venv
#   3. python editor\edit.py doctor         (checks ffmpeg, the face model and the fonts)
param([switch]$InstallUv)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".venv\Scripts\python.exe"
# the uv installer adds uv to the user PATH for NEW windows only, so also look in its install folders
$uvDirs = @($env:UV_INSTALL_DIR, $env:XDG_BIN_HOME, "$HOME\.local\bin", "$HOME\.cargo\bin") | Where-Object { $_ }
function Find-Uv {
  $c = Get-Command uv -ErrorAction SilentlyContinue
  if ($c) { return $c }
  $d = $uvDirs | Where-Object { Test-Path (Join-Path $_ "uv.exe") } | Select-Object -First 1
  if ($d) { $env:Path = "$d;$env:Path"; return (Get-Command uv -ErrorAction SilentlyContinue) }
  return $null
}
$uv = Find-Uv
if (-not (Test-Path $py)) {
  # uv fetches Python 3.12, and that Python makes the .venv itself: Windows Smart App Control blocks the launcher
  # that "uv venv" puts in .venv\Scripts, but lets the standard one through
  $uvVenv = {
    Write-Host "+ uv python install 3.12"; uv python install 3.12
    if ($LASTEXITCODE -ne 0) { Write-Host "uv could not install Python 3.12 (see the error above)."; exit 1 }
    $base = (uv python find 3.12).Trim()
    Write-Host "+ $base -m venv .venv"; & $base -m venv .venv
    if ($LASTEXITCODE -ne 0) { Write-Host "Making .venv failed (see the error above)."; exit 1 }
  }
  if ($uv) { & $uvVenv }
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
    if (-not $made -and -not $InstallUv) {
      Write-Host "No usable Python (3.10 to 3.13) and no uv found. With the person's yes, run this again with -InstallUv"
      Write-Host "(it installs uv for this user only and carries on):"
      Write-Host "  powershell -ExecutionPolicy Bypass -File setup.ps1 -InstallUv"
      exit 1
    }
    if (-not $made) {
      Write-Host "+ irm https://astral.sh/uv/install.ps1 | iex   (uv, this user only)"
      # older Windows 10 PowerShell may not offer TLS 1.2 by default, and astral.sh needs it
      [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
      try { Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression }
      catch { Write-Host "Could not download or install uv ($($_.Exception.Message)). Check the internet connection or proxy, then run setup.ps1 -InstallUv again."; exit 1 }
      $uv = Find-Uv
      if (-not $uv) { Write-Host "uv installed but uv.exe was not found in $($uvDirs -join ', '). Open a new PowerShell and run setup.ps1 again."; exit 1 }
      Write-Host "+ uv found at $($uv.Source)"
      & $uvVenv
    }
  }
}
try { & $py -c "import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)" }
catch { Write-Host "Windows would not run .venv\Scripts\python.exe ($($_.Exception.Message)). Delete the .venv folder and run setup.ps1 again; if it is blocked again, move this folder into Documents and retry."; exit 1 }
if ($LASTEXITCODE -ne 0) { Write-Host "The Python in .venv is not 3.10-3.13. Delete .venv, install uv or Python 3.12, and run this again."; exit 1 }
if ($uv) { Write-Host "+ uv pip install --python $py -r requirements.txt"; uv pip install --python $py -r requirements.txt }
else { Write-Host "+ $py -m pip install -r requirements.txt"; & $py -m pip install -r requirements.txt }
Write-Host "+ $py editor\edit.py doctor"; & $py editor\edit.py doctor
