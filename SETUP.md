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

- "No Python 3.10-3.13 and no uv found": ask their yes to install uv (one user-level program, https://docs.astral.sh/uv/). Windows: after the yes, run `powershell -ExecutionPolicy Bypass -File setup.ps1 -InstallUv`; it installs uv and finishes setup in one go. Mac/Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`, then run setup again.
- A package fails to install: show them the error line and stop. Do not try other installers without asking.
- `note HDR phone clips`: the editor still works; ask them to film with HDR off.

Check any time with `PY editor/edit.py doctor`.

A laptop with 8 GB of memory is enough. A 1-minute clip takes a few minutes to plan and a few more to render.

## On a Mac
- Apple Silicon (M1 and later) and Intel Macs both work. `bash setup.sh` is the same command; the "Mac test" in this repo's Actions tab runs it, plus a test edit, on GitHub's Apple Silicon and Intel Macs, including a new-Mac route with no Python tools installed.
- If `setup.sh` stops on Python: Macs ship without a usable Python 3.10-3.13. Ask their yes, then install uv with `curl -LsSf https://astral.sh/uv/install.sh | sh`, open a new Terminal, and run `bash setup.sh` again.
- If macOS asks whether Terminal (or the Claude Code app) may access the Desktop, Documents or Downloads folder, they must tap Allow so the editor can read the clips. Or put the clips inside this kit's `projects/<name>/raw/` folder, which needs no permission.
- AirDrop iPhone clips are HDR by default; if `doctor` says the ffmpeg has no zscale, run `brew install ffmpeg` (only with their yes) or ask them to film with HDR off.
- Anything else that fails on a Mac: read the error, fix it inside this kit or with the one user-level install it needs (always with their yes), and add what you did to the lessons in `brain/lessons/` so the next run starts from it.
