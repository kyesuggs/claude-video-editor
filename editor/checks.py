#!/usr/bin/env python3
"""Step 5: check the DELIVERED file (never the plan). Run after every render, before anyone is shown the video.

  python editor/checks.py <project> [--name edit] [--no-listen]
  python editor/checks.py --file some.mp4          (face, dead air, format and loudness only: any video)

Prints PASS / FAIL / NOT-JUDGED per check, writes out/<name>.checks.json and a contact sheet out/<name>.sheet.jpg.
Exit 0 = every hard check passed, 1 = a hard check failed, 2 = a check could not be judged (a 2 is never a pass).

Hard checks
  format        1080x1920, 30 fps, has sound
  face-framed   the face box is fully inside the frame on >= 98% of frames sampled once a second
  dead-air      no stretch over 0.40 s with nobody talking (the first 0.2 s and last 0.5 s don't count; a pause held on
                purpose goes in edl "holds": [{"t0": .., "t1": .., "hold_reason": ".."}])
  first-word    the first word lands within 0.30 s
  end-hold      0.10 to 1.30 s of picture after the last word (not clipped, not dragging)
  captions      >= 90% of the words HEARD in the final file (a fresh transcription) are on screen as captions at that
                moment, and the caption pixels are really in the picture
  hook-card     a title is on screen inside the first 3 s (in the layout and in the pixels)
  text-safe     every caption and card sits inside the app safe zone and off the face
  loudness      -14 LUFS +-0.7, true peak <= -1.5 dBTP
Advisory (printed, never a fail): length over 60 s, words a minute outside 160-270, a voice jump over 4.5 dB at a cut,
6 s or more with nothing but face and captions.
These checks measure. They do not watch or listen: look at the contact sheet yourself and say what you could not judge."""
import json, os, sys
import numpy as np
from common import (project_dir, load_json, save_json, probe, read_frames, read_audio, voiced_mask, silent_spans, Faces,
                    norm_word, W, H, FPS, SAFE_X0, SAFE_X1, SAFE_Y0, SAFE_Y1, BUTTONS_Y)

FACE_OK = 0.98
MAX_GAP = 0.40
CAPTION_OK = 0.90
SKIP_HEAD, SKIP_TAIL = 0.20, 0.50


def res(name, ok, info, hard=True):
    return dict(check=name, ok=None if ok is None else bool(ok), info=info, hard=hard)


def face_check(path, info, det=None, skip=()):
    """skip: [t0, t1] spans that are meant to have no face (a full-screen clip or the end card)."""
    det = det or Faces()
    w = 540; h = int(round(info['h'] * w / info['w'] / 2)) * 2
    rows = []
    for i, im in enumerate(read_frames(path, f'fps=1,scale={w}:{h}', w, h)):
        if any(a - 0.6 <= i <= b + 0.6 for a, b in skip):     # an fps=1 sample can sit up to 0.5 s from its second
            continue
        f = det.detect(im)
        if not f:
            rows.append((i, None, False)); continue
        b = f[0]
        rows.append((i, [round(v * info['w'] / w) for v in b[:4]], b[0] >= 0 and b[1] >= 0 and b[2] <= w and b[3] <= h))
    n = len(rows)
    if not n:
        return res('face-framed', None, 'no frames could be read'), rows
    good = sum(1 for r in rows if r[2])
    bad = [f'{r[0]} s ({"no face found" if r[1] is None else "face runs off the frame"})' for r in rows if not r[2]]
    return res('face-framed', good / n >= FACE_OK, f'{good}/{n} sampled frames ({100 * good / n:.0f}%) have the whole face in frame '
               f'[{det.name}, 1 frame a second' + (', full-screen spans left out' if skip else '') + ']' + (': ' + ', '.join(bad[:8]) if bad else '')), rows


def dead_air(path, holds):
    a = read_audio(path, 16000)
    if len(a) < 1600:
        return res('dead-air', None, 'no sound could be read'), [], 0, None, None
    m = voiced_mask(a); dur = len(a) / 16000
    sp = silent_spans(m)
    voiced = np.flatnonzero(m)
    first = voiced[0] / 100 if len(voiced) else None
    last = (voiced[-1] + 1) / 100 if len(voiced) else None
    mid = [(max(s, SKIP_HEAD), e) for s, e in sp if e < dur - SKIP_TAIL and e > SKIP_HEAD]
    fails, held = [], []
    for s, e in mid:
        if e - s > MAX_GAP:
            why = next((x.get('hold_reason') for x in holds or [] if x.get('hold_reason') and x['t0'] - 0.05 <= s and e <= x['t1'] + 0.05), None)
            (held if why else fails).append((round(s, 2), round(e, 2), round(e - s, 2), why))
    longest = max((e - s for s, e in mid), default=0)
    info = f'{len(mid)} quiet spans, longest {longest:.2f} s (max {MAX_GAP:.2f})'
    if fails:
        info += '; too long: ' + ', '.join(f'{s}-{e} s ({n} s)' for s, e, n, _ in fails[:6])
    if held:
        info += f'; {len(held)} held on purpose'
    return res('dead-air', not fails, info), mid, dur, first, last


def pixels(path, t, box, info):
    """The frame at t, cropped to box (given in 1080x1920 units)."""
    k = info['w'] / W
    fr = next(read_frames(path, f'scale={info["w"]}:{info["h"]}', info['w'], info['h'], ss=max(0, t), t=0.2), None)
    if fr is None:
        return None
    x0, y0, x1, y1 = [int(v * k) for v in box]
    return fr[max(0, y0):y1, max(0, x0):x1]


def captions_check(path, layout, info, listen=True):
    caps = layout.get('captions') or []
    if not caps:
        return res('captions', False, 'the render has no captions (edl "captions" is off?)')
    # 1. the pixels: bright caption text really is in the picture
    lit, tried = 0, 0
    for c in caps[::max(1, len(caps) // 10)]:
        p = pixels(path, (c['t0'] + c['t1']) / 2, c['box'], info)
        if p is None or not p.size:
            continue
        tried += 1
        white = ((p.min(2) > 215).mean())
        lit += white > 0.04
    if not tried:
        return res('captions', None, 'could not read caption frames')
    if not listen:
        return res('captions', None, f'caption pixels seen on {lit}/{tried} sampled captions; the heard-words check was skipped (--no-listen)')
    # 2. the words: a fresh transcription of the final file against what is on screen at that moment
    from transcribe import words_of
    heard = [w for w in words_of(path) if norm_word(w[2])]
    if not heard:
        return res('captions', None, 'the speech model heard no words in the final file')
    shown = [(w[0], w[1], norm_word(w[2])) for c in caps for w in c['words']]
    hit, missed = 0, []
    for w in heard:
        nw = norm_word(w[2]); mid = (w[0] + w[1]) / 2
        on = [c for c in caps if c['t0'] - 0.5 <= mid <= c['t1'] + 0.5]
        if on and any(abs(s[0] - w[0]) <= 0.8 for s in shown):
            hit += 1
        else:
            missed.append(f'{w[2]}@{w[0]:.1f}')
    # same words? (names fixed with caption_fixes count as shown)
    cap_txt = ' '.join(s[2] for s in shown); heard_txt = ' '.join(norm_word(w[2]) for w in heard)
    from difflib import SequenceMatcher
    same = SequenceMatcher(None, heard_txt.split(), cap_txt.split()).ratio()
    cov = hit / len(heard)
    ok = cov >= CAPTION_OK and lit >= max(1, int(0.8 * tried))
    return res('captions', ok, f'{hit}/{len(heard)} heard words ({100 * cov:.0f}%) have a caption on screen; caption pixels seen on '
               f'{lit}/{tried} sampled captions; caption text matches the heard words {100 * same:.0f}%'
               + (f'; no caption for: {", ".join(missed[:8])}' if missed else ''))


def card_check(path, layout, info):
    c = layout.get('card')
    if not c:
        return res('hook-card', False, 'no hook card: set "hook_text" in work/edl.json and render again')
    if c['t0'] >= 3.0:
        return res('hook-card', False, f'the hook card starts at {c["t0"]} s, after the first 3 s')
    p = pixels(path, min(1.0, (c['t0'] + c['t1']) / 2), c['box'], info)
    if p is None or not p.size:
        return res('hook-card', None, 'could not read the frame')
    dark = (p.max(2) < 60).mean(); white = (p.min(2) > 215).mean()
    ok = dark > 0.45 and white > 0.03
    return res('hook-card', bool(ok), f'"{c["text"]}" on screen {c["t0"]}-{c["t1"]} s; in the pixels at 1.0 s: box {100 * dark:.0f}%, '
               f'letters {100 * white:.0f}%')


def safe_check(layout):
    bad = []
    for kind, items in (('caption', layout.get('captions') or []), ('card', [layout['card']] if layout.get('card') else [])):
        for c in items:
            x0, y0, x1, y1 = c['box']
            if y0 < SAFE_Y0 or y1 > SAFE_Y1 or x0 < SAFE_X0 - 60 or x1 > W - SAFE_X0:
                bad.append(f'{kind} "{c["text"][:24]}" at {c["t0"]} s is outside the safe zone (box {c["box"]})')
            elif kind == 'card' and x1 > SAFE_X1:
                bad.append(f'card "{c["text"][:24]}" runs under the app buttons on the right (x {x1} > {SAFE_X1})')
            if c.get('on_face'):
                bad.append(f'{kind} "{c["text"][:24]}" at {c["t0"]} s sits on the face')
    for c in (layout.get('fx') or {}).get('cards') or []:
        if c.get('full'):
            continue
        x0, y0, x1, y1 = c['box']
        name = f'{c.get("type", "card")} card at "{c.get("at")}" ({c["t0"]} s)'
        right = W - 24 if y1 <= BUTTONS_Y else SAFE_X1 + 60          # above the app buttons a card may reach the edge
        if y0 < SAFE_Y0 or y1 > SAFE_Y1 or x0 < 24 or x1 > right:
            bad.append(f'{name} is outside the safe zone (box {c["box"]})')
        if c.get('on_face'):
            bad.append(f'{name} sits on the face')
    e = (layout.get('fx') or {}).get('end')
    if e and e.get('box'):
        x0, y0, x1, y1 = e['box']
        if y0 < SAFE_Y0 or y1 > SAFE_Y1 or x0 < SAFE_X0 - 60 or x1 > SAFE_X1 + 60:
            bad.append(f'end card at {e["t0"]} s is outside the safe zone (box {e["box"]})')
        if e.get('on_face'):
            bad.append(f'end card at {e["t0"]} s sits on the face')
    return res('text-safe', not bad, 'all text, side cards and the end card inside y 384-1248, clear of the buttons, off the face' if not bad else '; '.join(bad[:5]))


def loudness(path):
    from render import measure
    try:
        i, tp = measure(['-i', path])
    except Exception as e:
        return res('loudness', None, f'could not measure: {e}')
    return res('loudness', abs(i + 14) <= 0.7 and tp <= -1.5 + 0.05, f'{i:.1f} LUFS (want -14 +-0.7), true peak {tp:.1f} dBTP (want <= -1.5). '
               'Measured; nobody listened.')


def check_file(path, layout=None, listen=True, sheet_to=None):
    R = []
    try:
        info = probe(path)
    except Exception as e:
        return [res('format', None, f'could not read the file: {e}')]
    prev = bool(layout and layout.get('preview'))
    okf = (info['w'], info['h']) == ((540, 960) if prev else (W, H)) and abs(info['fps'] - FPS) < 0.5 and info['audio']
    R.append(res('format', okf, f'{info["w"]}x{info["h"]}, {info["fps"]:g} fps, {info["dur"]:.2f} s, sound {"yes" if info["audio"] else "NO"}'
                 + (' (preview size)' if prev else '')))
    fr, rows = face_check(path, info, skip=(layout or {}).get('fullscreen') or ())
    R.append(fr)
    stem = (layout or {}).get('voice_stem')
    if (layout or {}).get('sound', {}).get('music') and stem and os.path.exists(stem):
        # a music bed fills the gaps, so the energy reader cannot find them in the mix: measure the voice track that was mixed in
        da, mid, dur, first, last = dead_air(stem, layout.get('holds'))
        da['info'] += ' (measured on the voice track; the delivered file has a music bed)'
    else:
        da, mid, dur, first, last = dead_air(path, (layout or {}).get('holds'))
    R.append(da)
    if first is not None:
        R.append(res('first-word', first <= 0.30, f'the voice starts at {first:.2f} s (max 0.30)'))
        hold = info['dur'] - last
        R.append(res('end-hold', 0.10 <= hold <= 1.30, f'{hold:.2f} s after the last word (0.10 to 1.30)'))
    if layout:
        R.append(captions_check(path, layout, info, listen))
        R.append(card_check(path, layout, info))
        R.append(safe_check(layout))
        nb = (layout.get('fx') or {}).get('not_placed') or []
        if (layout.get('fx') or {}).get('cards') or nb or (layout.get('fx') or {}).get('end'):
            R.append(res('effects-placed', not nb, 'every effect in work/fx.json landed on its words' if not nb else
                         'not placed: ' + '; '.join(nb[:4]) + ' (use words the video says, as heard in work/*.words.json)'))
    R.append(loudness(path))
    # advisory
    if info['dur'] > 60:
        R.append(res('length', False, f'{info["dur"]:.0f} s is over 60 s', hard=False))
    if layout:
        words = sum(len(c['words']) for c in layout.get('captions') or [])
        wpm = words / max(info['dur'], 1) * 60
        R.append(res('pace', 160 <= wpm <= 270, f'{wpm:.0f} words a minute (160-270 is the usual range)', hard=False))
        lv = [s.get('voice_db') for s in layout['segments'] if s.get('voice_db') is not None]
        jump = max((abs(a - b) for a, b in zip(lv, lv[1:])), default=0)
        R.append(res('voice-level', jump <= 6.0, f'biggest raw level jump between phrases {jump:.1f} dB (levelled in the render up to 6 dB)', hard=False))
        fxl = layout.get('fx') or {}
        ev = sorted([s['out_t0'] for s in layout['segments']] + [layout['duration']] + [c['t0'] for c in fxl.get('cards') or []]
                    + [p['t'] for p in (fxl.get('punch') or []) + (fxl.get('pop') or [])] + ([fxl['end']['t0']] if fxl.get('end') else []))
        still = max((b - a for a, b in zip(ev, ev[1:])), default=0)
        R.append(res('picture-change', still < 6.0, f'longest stretch with no cut or graphic: {still:.1f} s (aim under 6 s: add a punch-in, '
                     'a number on screen or a cutaway)', hard=False))
    if sheet_to:
        try:
            from sheet import sheet
            sheet(path, sheet_to)
        except Exception as e:
            print('contact sheet failed:', e)
    return R


def report(R):
    worst = 0
    for r in R:
        tag = 'PASS' if r['ok'] else ('NOT-JUDGED' if r['ok'] is None else ('FAIL' if r['hard'] else 'NOTE'))
        if r['hard']:
            worst = max(worst, 0 if r['ok'] else (2 if r['ok'] is None else 1)) if worst != 1 else 1
            if r['ok'] is False:
                worst = 1
        print(f'{tag:11s} {r["check"]:15s} {r["info"]}')
    print('== ' + {0: 'PASS: every hard check passed', 1: 'FAIL: fix the FAIL lines and render again', 2: 'BLOCKED: a check could not be judged; that is not a pass'}[worst])
    return worst


def main():
    if '--file' in sys.argv:
        path = sys.argv[sys.argv.index('--file') + 1]
        sys.exit(report(check_file(path, None, False, os.path.splitext(path)[0] + '.sheet.jpg')))
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    proj = project_dir(sys.argv[1])
    name = sys.argv[sys.argv.index('--name') + 1] if '--name' in sys.argv else 'edit'
    path = os.path.join(proj, 'out', name + '.mp4')
    layout = load_json(os.path.join(proj, 'out', name + '.layout.json'))
    if not os.path.exists(path) or not layout:
        sys.exit(f'No render at {path}: run render.py first.')
    R = check_file(path, layout, '--no-listen' not in sys.argv, os.path.join(proj, 'out', name + '.sheet.jpg'))
    rc = report(R)
    save_json(os.path.join(proj, 'out', name + '.checks.json'), dict(file=path, exit=rc, checks=R))
    print(f'contact sheet: {os.path.join(proj, "out", name + ".sheet.jpg")}  (open it and LOOK before you say anything about the video)')
    sys.exit(rc)


if __name__ == '__main__':
    main()
