#!/usr/bin/env bash
# Mac / Linux setup. Installs NOTHING system-wide: it makes a .venv folder here and puts the Python packages in it.
#   bash setup.sh
# What it runs (read this before you run it):
#   1. uv venv --python 3.12 .venv          (if uv is installed; uv fetches its own Python 3.12)
#      or: python3 -m venv .venv            (if no uv: needs Python 3.10 to 3.13)
#   2. pip install -r requirements.txt      (numpy, pillow, opencv, faster-whisper, imageio-ffmpeg) into .venv
#   3. python editor/edit.py doctor         (checks ffmpeg, the face model and the fonts)
# ffmpeg: uses the one on your PATH if you have it; otherwise the copy that imageio-ffmpeg brings.
# The speech model (about 460 MB) downloads once, the first time you transcribe.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  if command -v uv >/dev/null 2>&1; then
    echo "+ uv venv --python 3.12 .venv"; uv venv --python 3.12 .venv
  else
    PY=""
    for c in python3.12 python3.11 python3.13 python3.10 python3; do
      if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)'; then PY=$c; break; fi
    done
    [ -n "$PY" ] || { echo "No Python 3.10-3.13 and no uv found. Install uv (https://docs.astral.sh/uv/) or Python 3.12, then run this again."; exit 1; }
    echo "+ $PY -m venv .venv"; "$PY" -m venv .venv
  fi
fi
if command -v uv >/dev/null 2>&1; then
  echo "+ uv pip install --python .venv/bin/python -r requirements.txt"; uv pip install --python .venv/bin/python -r requirements.txt
else
  echo "+ .venv/bin/python -m pip install -r requirements.txt"; .venv/bin/python -m pip install --upgrade pip >/dev/null; .venv/bin/python -m pip install -r requirements.txt
fi
echo "+ .venv/bin/python editor/edit.py doctor"; .venv/bin/python editor/edit.py doctor
