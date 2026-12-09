#!/usr/bin/env python3
"""Contact sheet: frames of a video in one picture, each stamped with its time, so Claude can LOOK at the render.

  python editor/sheet.py <video.mp4> [out.jpg] [--every 1.0] [--compare other.mp4]

--compare puts a second video's frames beside the first (same times), for a side-by-side with a reference video.
A contact sheet shows framing, captions and cards. It does not show motion and it has no sound."""
import os, sys
from PIL import Image, ImageDraw
from common import probe, read_frames, font


def grab(path, every, tw=270):
    info = probe(path)
    th = int(round(info['h'] * tw / info['w'] / 2)) * 2
    out = []
    for i, fr in enumerate(read_frames(path, f'fps=1/{every},scale={tw}:{th}', tw, th)):
        out.append((i * every, Image.fromarray(fr)))
    return out, tw, th, info


def sheet(path, out=None, every=None, compare=None, cols=None):
    info = probe(path)
    every = every or max(0.5, round(info['dur'] / 24, 1))
    A, tw, th, _ = grab(path, every)
    B = grab(compare, every, tw)[0] if compare else []
    f = font(22)
    cells = []
    for i in range(max(len(A), len(B)) if compare else len(A)):
        for tag, L in ((('A' if compare else ''), A),) + (((('B'), B),) if compare else ()):
            if i < len(L):
                t, im = L[i]
                im = im.copy()
                d = ImageDraw.Draw(im)
                d.rectangle([0, 0, 118, 30], fill=(0, 0, 0))
                d.text((6, 3), f'{tag} {t:.1f}s'.strip(), font=f, fill=(255, 255, 255))
            else:
                im = Image.new('RGB', (tw, A[0][1].height if A else th), (30, 30, 30))
            cells.append(im)
    cols = cols or (8 if compare else 6)
    rows = (len(cells) + cols - 1) // cols
    ch = cells[0].height
    S = Image.new('RGB', (cols * tw, rows * ch), (20, 20, 20))
    for i, im in enumerate(cells):
        S.paste(im.resize((tw, ch)), ((i % cols) * tw, (i // cols) * ch))
    out = out or os.path.splitext(path)[0] + '.sheet.jpg'
    S.save(out, quality=85)
    return out


if __name__ == '__main__':
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    if not a:
        sys.exit(__doc__)
    opt = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
    vals = {opt('--every'), opt('--compare')}
    a = [x for x in a if x not in vals]
    print(sheet(a[0], a[1] if len(a) > 1 else None, float(opt('--every')) if opt('--every') else None, opt('--compare')))
