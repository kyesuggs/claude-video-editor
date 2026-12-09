# Setup (once)

Works on Mac, Windows and Linux. Nothing is installed system-wide: a `.venv` folder is made inside this kit and everything goes in there. Delete the kit folder and it is all gone.

Tell the person, in one message, what will be installed, then ask for their yes:

- A private Python 3.12 in `.venv` (via `uv` if they have it, else their own Python 3.10-3.13).
- Five free Python packages: numpy, pillow, opencv (finds the face), faster-whisper (hears the words), imageio-ffmpeg (brings ffmpeg if they don't have it). About 500 MB.
- The speech model (about 460 MB) downloads by itself the first time a clip is transcribed.

After their yes, run one command from this folder:

- Mac / Linux: `bash setup.sh`
- Windows: `powershell -ExecutionPolicy Bypass -File setup.ps1`

It ends with `== ready`. If it does not:

- "No Python 3.10-3.13 and no uv found": ask their yes to install uv (one user-level program, https://docs.astral.sh/uv/). Mac/Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`. Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`. Then run setup again.
- A package fails to install: show them the error line and stop. Do not try other installers without asking.
- `note HDR phone clips`: the editor still works; ask them to film with HDR off.

Check any time with `PY editor/edit.py doctor`.

A laptop with 8 GB of memory is enough. A 1-minute clip takes a few minutes to plan and a few more to render.
