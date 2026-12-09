#!/usr/bin/env python3
"""Cover picture: the sharpest frame of the render where the whole face is found, with the title in the top band.

  python editor/cover.py <project> [--name edit] [--title "Words on the cover"] [--at 3.2] [--any-frame]

Writes out/<name>.cover.jpg and prints the time it used (set the same time as the cover frame in the app).
It picks by measurement (whole face found, no caption on screen, sharpness). It cannot tell if the eyes are open or the expression is good:
open the picture and look, and pass --at <seconds> to choose another frame."""
import os, sys
import numpy as np
from PIL import Image
from common import project_dir, load_json, probe, read_frames, Faces, W, H, SAFE_X0, SAFE_X1, SAFE_Y0, SAFE_Y1
from render import card_patch


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    opt = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
    proj = project_dir(sys.argv[1]); name = opt('--name') or 'edit'
    path = os.path.join(proj, 'out', name + '.mp4')
    layout = load_json(os.path.join(proj, 'out', name + '.layout.json'), {})
    info = probe(path)
    import cv2
    det = Faces()
    best = None
    if opt('--at'):
        t = float(opt('--at'))
        best = (0, t, next(read_frames(path, f'scale={W}:{H}', W, H, ss=t, t=0.2)))
    else:
        card_end = (layout.get('card') or {}).get('t1', 0)
        caps = [] if '--any-frame' in sys.argv else (layout.get('captions') or [])
        for i, fr in enumerate(read_frames(path, f'fps=4,scale={W}:{H}', W, H)):
            t = i / 4
            if t < card_end + 0.2:          # after the hook card, so the cover carries only its own title
                continue
            if any(c['t0'] - 0.05 <= t <= c['t1'] + 0.05 for c in caps):   # no burned-in caption under the cover title
                continue
            f = det.detect(fr[::2, ::2])
            if not f or f[0][0] < 0 or f[0][1] < 0 or f[0][2] > W / 2 or f[0][3] > H / 2:
                continue
            x0, y0, x1, y1 = [int(v * 2) for v in f[0][:4]]
            sharp = cv2.Laplacian(cv2.cvtColor(fr[max(0, y0):y1, max(0, x0):x1], cv2.COLOR_RGB2GRAY), cv2.CV_64F).var()
            if best is None or sharp > best[0]:
                best = (sharp, t, fr.copy())
    if best is None:
        sys.exit('No frame with a whole face and no caption found. Pass --at <seconds> (or --any-frame) to choose one.')
    im = Image.fromarray(best[2]).convert('RGBA')
    title = opt('--title') or (layout.get('card') or {}).get('text')
    if title:
        p = card_patch(title, 64, SAFE_X1 - SAFE_X0)
        y = SAFE_Y0
        f = det.detect(best[2][::2, ::2])
        if f:       # keep the title off the head (face box grown 45% up for hair); else put it on the chest
            fy0, fy1 = f[0][1] * 2, f[0][3] * 2
            head_top = fy0 - 0.45 * (fy1 - fy0)
            if head_top - 24 - p.height >= 250:      # the top band (y 250 down), just above the hair
                y = int(min(SAFE_Y0, head_top - 24 - p.height))
            else:
                y = int(min(SAFE_Y1 - p.height, fy1 + 0.6 * (fy1 - fy0)))
        im.alpha_composite(p, ((SAFE_X0 + SAFE_X1 - p.width) // 2, y))
    out = os.path.join(proj, 'out', name + '.cover.jpg')
    im.convert('RGB').save(out, quality=92)
    print(f'{out}: frame at {best[1]:.2f} s' + (f', title "{title}"' if title else ', no title'))


if __name__ == '__main__':
    main()
