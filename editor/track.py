#!/usr/bin/env python3
"""Step 2: find the face in every raw clip, so every crop keeps it in frame.
Writes work/<clip>.track.json = {w, h, fps, dur, frames: [{t, face: [x0, y0, x1, y1] or null}]} in source pixels.

  python editor/track.py <project> [--force]

Reads 5 frames a second at 640 px wide. When there are several faces it follows the biggest one first, then whichever
is nearest to where the face just was (so a person walking behind you doesn't steal the crop)."""
import os, sys
import numpy as np
from common import project_dir, raw_clips, work, probe, read_frames, save_json, load_json, Faces

TRACK_FPS = 5
TRACK_W = 640


def track_clip(path, det=None):
    det = det or Faces()
    info = probe(path)
    w = TRACK_W
    h = int(round(info['h'] * w / info['w'] / 2)) * 2
    k = info['w'] / w
    frames, last = [], None
    for i, im in enumerate(read_frames(path, f'fps={TRACK_FPS},scale={w}:{h}', w, h)):
        faces = det.detect(im)
        pick = None
        if faces:
            if last is None:
                pick = faces[0]
            else:
                lc = ((last[0] + last[2]) / 2, (last[1] + last[3]) / 2)
                pick = min(faces, key=lambda b: ((b[0] + b[2]) / 2 - lc[0]) ** 2 + ((b[1] + b[3]) / 2 - lc[1]) ** 2)
            last = pick
        frames.append(dict(t=round(i / TRACK_FPS, 3), face=[round(v * k, 1) for v in pick[:4]] if pick else None))
    _smooth(frames)
    return dict(src=os.path.basename(path), w=info['w'], h=info['h'], fps=info['fps'], dur=info['dur'], hdr=info['hdr'],
                tool=det.name, frames=frames)


def _smooth(frames, n=3):
    vals = [f['face'] for f in frames]
    for i, f in enumerate(frames):
        if vals[i] is None:
            continue
        win = [v for v in vals[max(0, i - n // 2): i + n // 2 + 1] if v is not None]
        f['face'] = [round(float(x), 1) for x in np.median(np.array(win), 0)]


def faces_between(tr, t0, t1):
    """The face boxes tracked inside [t0, t1] of a clip (at least the nearest one)."""
    fr = [f for f in tr['frames'] if f['face']]
    if not fr:
        return []
    hit = [f['face'] for f in fr if t0 - 0.11 <= f['t'] <= t1 + 0.11]
    if not hit:
        hit = [min(fr, key=lambda f: abs(f['t'] - (t0 + t1) / 2))['face']]
    return hit


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    proj = project_dir(sys.argv[1])
    det = Faces()
    for c in raw_clips(proj):
        out = work(proj, c, '.track.json')
        if '--force' not in sys.argv and os.path.exists(out) and os.path.getmtime(out) > os.path.getmtime(c):
            tr = load_json(out)
        else:
            tr = track_clip(c, det)
            save_json(out, tr)
        n = len(tr['frames']); got = sum(1 for f in tr['frames'] if f['face'])
        print(f'{os.path.basename(c)}: {tr["w"]}x{tr["h"]} {tr["dur"]:.1f} s, face found on {got}/{n} sampled frames '
              f'({tr["tool"]}){" HDR" if tr.get("hdr") else ""}', flush=True)
        if n and got / n < 0.8:
            print('  WARNING: the face is missing on more than 20% of this clip. Crops there fall back to the centre.')


if __name__ == '__main__':
    main()
