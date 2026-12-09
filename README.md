# Editor kit

**You need Claude Code for this** (https://claude.com/claude-code, needs a paid Claude plan or an API account). It runs on Mac, Windows and Linux.

Film yourself talking. Claude Code cuts the bad takes and the dead air, keeps your face framed and punched in, adds captions, a hook title, cards that pop in beside you as you say a number or a list, and an end "Comment" card, evens out the colour between takes, levels the sound, checks the result and learns from every video. It all runs on your own computer with free tools. Free.

## Use it
1. Install Claude Code (https://claude.com/claude-code) and open it in this folder.
2. Say: "Set me up and edit my first video."

Claude reads `CLAUDE.md` (the editing rules), sets up the tools (`SETUP.md`), asks you about 8 questions (`INTERVIEW.md`), then edits the clip you give it.

## What is in here
- `CLAUDE.md`: every editing rule and the reason for it.
- `editor/`: the tools. `edit.py` runs them: `new`, `plan`, `render`, `check`, `doctor`.
- `brain/`: your profile, hook bank, ideas, lessons and scoreboard. It starts almost empty and fills up as you post.
- `projects/`: one folder per video (`raw/` in, optional `broll/` for your own screen recordings or clips, `out/` finished).
- `POSTING.md`: scheduling through Zernio, only after your yes.

## Honest limits
Claude measures the video and looks at still frames; it cannot watch or listen. Watch every video yourself with sound on before you post. The cards come from a few built-in templates (numbers, a percent ring, a list, a calendar day, simple icons) and only show words you say; cutaways are your own footage. No stock clips, no generated pictures.

## Licences
The kit's own code and text: see `LICENSE` once the owner adds one. Bundled: the Inter font (SIL Open Font License, `editor/fonts/OFL.txt`) and the YuNet face model from OpenCV Zoo (MIT, `editor/models/LICENSE-yunet.txt`). The Python packages are installed from PyPI under their own licences.
