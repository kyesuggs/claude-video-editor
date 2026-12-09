# Editor kit

Film yourself talking. Claude Code cuts the bad takes and the dead air, keeps your face framed, adds captions and a hook title, levels the sound, checks the result and learns from every video. It all runs on your own computer with free tools. FREE FOR NOW.

## Use it
1. Install Claude Code (https://claude.com/claude-code) and open it in this folder.
2. Say: "Set me up and edit my first video."

Claude reads `CLAUDE.md` (the editing rules), sets up the tools (`SETUP.md`), asks you about 8 questions (`INTERVIEW.md`), then edits the clip you give it.

## What is in here
- `CLAUDE.md`: every editing rule and the reason for it.
- `editor/`: the tools. `edit.py` runs them: `new`, `plan`, `render`, `check`, `doctor`.
- `brain/`: your profile, hook bank, ideas, lessons and scoreboard. It starts almost empty and fills up as you post.
- `projects/`: one folder per video (`raw/` in, `out/` finished).
- `POSTING.md`: scheduling through Zernio, only after your yes.

## Honest limits
Claude measures the video and looks at still frames; it cannot watch or listen. Watch every video yourself with sound on before you post. The kit makes a clean talking-head edit: it does not add b-roll or animations.

## Licences
The kit's own code and text: see `LICENSE` once the owner adds one. Bundled: the Inter font (SIL Open Font License, `editor/fonts/OFL.txt`) and the YuNet face model from OpenCV Zoo (MIT, `editor/models/LICENSE-yunet.txt`). The Python packages are installed from PyPI under their own licences.
