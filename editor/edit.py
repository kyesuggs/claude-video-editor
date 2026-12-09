#!/usr/bin/env python3
"""The whole edit in three commands.

  python editor/edit.py new <project>        make projects/<project>/raw (put the raw clips there)
  python editor/edit.py plan <project>       hear every clip, find the face, write the cut plan (work/plan.md, work/edl.json)
  python editor/edit.py render <project> [--name edit] [--preview]
                                             render work/edl.json, then run every check on the file and make a contact sheet
  python editor/edit.py check <project> [--name edit]     the checks alone
  python editor/edit.py broll <project>      list the optional b-roll in projects/<project>/broll/ and save a 4-frame
                                             strip of each (work/broll/<file>.jpg) so Claude can see what each shows
  python editor/edit.py doctor               is everything installed? (ffmpeg, speech model library, face model, fonts)

Between plan and render a person or Claude reads work/plan.md and edits work/edl.json: which phrases to keep, the
hook_text, caption_fixes for names the speech model got wrong, music. Exit code of render/check: 0 pass, 1 a hard
check failed, 2 a check could not be judged."""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def step(script, *args):
    return subprocess.run([sys.executable, os.path.join(HERE, script)] + list(args)).returncode


def doctor():
    ok = True
    try:
        sys.path.insert(0, HERE)
        import common
        v = common.run(['-version']).stdout.decode().splitlines()[0]
        print('ok   ffmpeg:', common.FFMPEG, '|', v[:60])
        print('ok   HDR phone clips:' if common.has_filter('zscale') else 'note HDR phone clips: this ffmpeg has no zscale; film with HDR off',
              'tone-mapped' if common.has_filter('zscale') else '')
    except SystemExit as e:
        print('FAIL ffmpeg:', e); ok = False
    for mod, why in (('numpy', 'numbers'), ('PIL', 'drawing captions (pillow)'), ('cv2', 'face tracking (opencv)'),
                     ('faster_whisper', 'hearing the words')):
        try:
            __import__(mod); print(f'ok   {mod}: {why}')
        except Exception as e:
            print(f'FAIL {mod} ({why}): {e}'); ok = False
            if 'Application Control' in str(e):
                print('     Windows Smart App Control blocked a file it does not know. Install uv (one line: '
                      'powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"), delete the .venv '
                      'folder, open a new PowerShell and run setup.ps1 again: the uv route uses Python 3.12, which got through.')
    try:
        d = common.Faces(); print('ok   face model:', d.name)
    except Exception as e:
        print('FAIL face model:', e); ok = False
    f = os.path.join(HERE, 'fonts', 'Inter-SemiBold.ttf')
    print('ok   font: Inter' if os.path.exists(f) else 'note font: Inter missing, a plain default font will be used')
    print('== ' + ('ready' if ok else 'not ready: run the setup again'))
    return 0 if ok else 1


VIDEO = ('.mp4', '.mov', '.m4v', '.mkv', '.webm', '.avi')


def broll(name):
    """One line per b-roll file plus a strip of 4 frames to look at."""
    sys.path.insert(0, HERE)
    from common import project_dir, probe, read_frames
    from PIL import Image
    p = project_dir(name)
    d = os.path.join(p, 'broll')
    files = sorted(f for f in os.listdir(d) if f.lower().endswith(VIDEO)) if os.path.isdir(d) else []
    if not files:
        print(f'No b-roll. Optional: put screen recordings or clips in {d} and run this again.')
        return 0
    out = os.path.join(p, 'work', 'broll'); os.makedirs(out, exist_ok=True)
    for f in files:
        src = os.path.join(d, f)
        try:
            info = probe(src)
        except Exception as e:
            print(f'skip {f}: could not read it ({e})'); continue
        dur = info['dur']
        w = 320; h = int(round(info['h'] * w / info['w'] / 2)) * 2
        frames = []
        for i in range(4):
            g = read_frames(src, f'scale={w}:{h}', w, h, ss=max(0.0, dur * (i + 0.5) / 4), t=0.2)
            fr = next(g, None); g.close()
            if fr is not None:
                frames.append(Image.fromarray(fr))
        if frames:
            strip = Image.new('RGB', (w * len(frames) + 8 * (len(frames) - 1), h), (0, 0, 0))
            for i, im in enumerate(frames):
                strip.paste(im, (i * (w + 8), 0))
            strip.save(os.path.join(out, f + '.jpg'), quality=85)
        print(f'broll/{f}: {dur:.1f} s, {info["w"]}x{info["h"]}, strip work/broll/{f}.jpg')
    return 0


def main():
    a = sys.argv[1:]
    if not a or a[0] in ('-h', '--help'):
        sys.exit(__doc__)
    cmd, rest = a[0], a[1:]
    if cmd == 'doctor':
        sys.exit(doctor())
    if not rest:
        sys.exit(__doc__)
    if cmd == 'new':
        sys.path.insert(0, HERE)
        from common import project_dir
        p = project_dir(rest[0])
        print(f'Project folder: {p}\nPut the raw clips in: {os.path.join(p, "raw")}\nOptional: write the script, one line per row, in {os.path.join(p, "script.md")}')
    elif cmd == 'plan':
        for s in ('transcribe.py', 'track.py', 'cuts.py'):
            rc = step(s, *rest)
            if rc:
                sys.exit(rc)
    elif cmd == 'render':
        rc = step('render.py', *rest)
        if rc:
            sys.exit(rc)
        sys.exit(step('checks.py', *[x for x in rest if x != '--preview']))
    elif cmd == 'check':
        sys.exit(step('checks.py', *rest))
    elif cmd == 'broll':
        sys.exit(broll(rest[0]))
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
