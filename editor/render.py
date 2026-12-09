#!/usr/bin/env python3
"""Step 4: render work/edl.json into a finished 1080x1920 video.

  python editor/render.py <project> [--name first-edit] [--preview]

Writes out/<name>.mp4 and out/<name>.layout.json (what landed where: every cut, crop, caption and the hook card).
--preview renders 540x960, fast, for checking the cut before the full render.

Picture: every kept phrase is cropped to 9:16 around the tracked face (face centre 40% down the frame, face about
FACE_TARGET of the frame height when the source is sharp enough), alternating a small punch-in at each cut so a
jump cut reads as a camera change, and every cut lands with a quick zoom settle. If the face moves inside a phrase the
crop follows it smoothly. Takes are colour-matched to each other and a dark face is lifted (work/fx.json "look").
Effects (work/fx.json, see fx.py): side cards that pop in beside the face, b-roll clips, emphasis punch-ins, the pop,
and the full-screen end comment card with the keyword typing in. Each is tied to the words that say it.
Words: white captions, 1-4 words at a time, timed to the heard words, at chest height below the face.
Hook: edl "hook_text" is a boxed title above the head from the first frame for "hook_seconds".
Sound: voice levelled phrase to phrase, short fades at every cut (no clicks), one soft code-made swish on the end card,
optional music bed 19 dB under the voice, delivered at -14 LUFS."""
import json, os, re, subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw
from common import (HERE, project_dir, work, load_json, save_json, read_frames, read_audio, voiced_mask, sdr_chain, run,
                    norm_word, font, FFMPEG, W, H, FPS, SR, SAFE_X0, SAFE_X1, SAFE_Y0, SAFE_Y1)
from track import faces_between
import fx as FX

FACE_Y = 0.40        # where the face centre sits, as a fraction of the frame height
FACE_TARGET = 0.25   # face height / frame height we zoom in to reach (when the source has the pixels); "frame": "wide" = 0.20
PUNCH = 1.08         # punch-in on every other phrase, so the face is 25% then 27% of the frame
MIN_SRC_W = 608      # never crop narrower than this many source pixels (keeps the upscale under about 1.8x)
FOLLOW_AT = 0.08     # follow the face when its centre moves more than this fraction of the crop inside a phrase
MARGIN = 0.05        # room kept around the face box, as a fraction of the crop width
TARGET_I, TARGET_TP = -14.0, -1.5
CAP_Y = 1150         # caption centre line (chest height); pushed down, never up, to stay off the face
SAMPLES = SR // FPS  # audio samples per video frame


def even(v):
    return int(v) // 2 * 2


def plan_timeline(edl, tracks):
    """Kept segments with source in/out (padded, on the frame grid) and output times."""
    kept = [s for s in edl['segments'] if s.get('keep')]
    if not kept:
        sys.exit('The edit list keeps nothing. Set "keep": true on the phrases you want in work/edl.json.')
    out, t = [], 0
    for i, s in enumerate(kept):
        tr = tracks[s['clip']]
        a = s['t0'] - (edl.get('head', 0.1) if i == 0 else s.get('pad_in', edl.get('pad_in', 0.08)))
        b = s['t1'] + (edl.get('tail', 0.35) if i == len(kept) - 1 else s.get('pad_out', edl.get('pad_out', 0.16)))
        a = max(0.0, a); b = min(tr['dur'], b)
        n = max(1, int(round((b - a) * FPS)))
        out.append(dict(seg=s, i=i, a=a, n=n, f0=t))
        t += n
    return out, t


def crop_for(item, tr):
    """The crop for one segment: dict(mode static|follow, cw, ch, xs, ys (per frame, source px), zoom, face (median box))."""
    sw, sh = tr['w'], tr['h']
    if sw / sh > W / H:
        ch0, cw0 = float(sh), sh * W / H
    else:
        cw0, ch0 = float(sw), sw * H / W
    n, a = item['n'], item['a']
    b = a + n / FPS
    faces = faces_between(tr, a, b)
    zmax = max(1.0, cw0 / MIN_SRC_W)
    user = item['seg'].get('zoom')
    punch = PUNCH if item['i'] % 2 else 1.0
    if not faces:
        z = min(float(user or 1.0), zmax)
        cw, ch = cw0 / z, ch0 / z
        xs = np.full(n, (sw - cw) / 2); ys = np.full(n, (sh - ch) / 2)
        return dict(mode='centre (no face found)', cw=cw, ch=ch, xs=xs, ys=ys, zoom=z, face=None)
    F = np.array(faces)
    cx, cy = (F[:, 0] + F[:, 2]) / 2, (F[:, 1] + F[:, 3]) / 2
    fh = float(np.median(F[:, 3] - F[:, 1])); fw = float(np.median(F[:, 2] - F[:, 0]))
    target = 0.20 if item['seg'].get('frame') == 'wide' else FACE_TARGET
    zb = min(max(1.0, target * ch0 / max(fh, 1)), zmax)               # base zoom: the face is big enough
    # the face must fit with room at this zoom
    zfit = min(cw0 / (fw * (1 + 4 * MARGIN) + 1), ch0 / (fh * 1.6 + 1))
    zb = max(1.0, min(zb, zfit))
    z = float(user) if user else min(zb * punch, zmax, max(1.0, zfit))
    z = max(1.0, min(z, zmax))
    cw, ch = cw0 / z, ch0 / z
    bw, bh = cw0 / zb, ch0 / zb
    mx, my = float(np.median(cx)), float(np.median(cy))
    move = max(float(cx.max() - cx.min()) / cw, float(cy.max() - cy.min()) / ch)
    if move > FOLLOW_AT and len(faces) >= 3:
        ft = np.array([f['t'] for f in tr['frames'] if f['face'] and a - 0.11 <= f['t'] <= b + 0.11])
        t = a + np.arange(n) / FPS
        k = min(len(ft), len(cx))
        fx = np.interp(t, ft[:k], cx[:k]); fy = np.interp(t, ft[:k], cy[:k])
        win = min(n, 25) | 1
        pad = win // 2
        sm = lambda v: np.convolve(np.pad(v, pad, mode='edge'), np.ones(win) / win, 'valid')
        fx, fy = sm(fx), sm(fy); mode = 'follow'
    else:
        fx, fy = np.full(n, mx), np.full(n, my); mode = 'static'
    # base crop places the face centre at FACE_Y; a punch-in zooms about the face so the face stays put across the cut
    bx0 = np.clip(fx - bw / 2, 0, sw - bw); by0 = np.clip(fy - FACE_Y * bh, 0, sh - bh)
    rx = (fx - bx0) / bw; ry = (fy - by0) / bh
    xs = np.clip(fx - rx * cw, 0, sw - cw); ys = np.clip(fy - ry * ch, 0, sh - ch)
    return dict(mode=mode, cw=cw, ch=ch, xs=xs, ys=ys, zoom=round(z, 3), face=[float(v) for v in np.median(F, 0)])


def face_out(c):
    """The median face box in OUTPUT pixels for a segment's crop (middle frame), or None."""
    if not c['face']:
        return None
    m = len(c['xs']) // 2
    k = W / c['cw']
    x0, y0, x1, y1 = c['face']
    return [(x0 - c['xs'][m]) * k, (y0 - c['ys'][m]) * k, (x1 - c['xs'][m]) * k, (y1 - c['ys'][m]) * k]


# ---------------- text ----------------
def text_patch(text, size, bold, fill=(255, 255, 255), stroke=5, hi=None, hi_fill=(255, 221, 51)):
    """RGBA image of one caption line with a dark outline (no box). hi = index of the word to colour."""
    f = font(size, bold)
    words = text.split(' ')
    d = ImageDraw.Draw(Image.new('RGBA', (8, 8)))
    sp = d.textlength(' ', font=f)
    ws = [d.textlength(w, font=f) for w in words]
    tw = int(sum(ws) + sp * (len(words) - 1)) + 2 * stroke + 4
    asc, desc = f.getmetrics()
    th = asc + desc + 2 * stroke + 4
    im = Image.new('RGBA', (tw, th), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = stroke + 2
    for i, w in enumerate(words):
        d.text((x, stroke + 2), w, font=f, fill=(hi_fill if hi == i else fill) + (255,), stroke_width=stroke,
               stroke_fill=(12, 12, 12, 255))
        x += ws[i] + sp
    return im


def card_patch(text, size, max_w):
    """RGBA boxed title: white words on a dark rounded box, wrapped to max_w."""
    f = font(size, True)
    d = ImageDraw.Draw(Image.new('RGBA', (8, 8)))
    lines, cur = [], ''
    for w in text.split():
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f) > max_w - 2 * 36 and cur:
            lines.append(cur); cur = w
        else:
            cur = t
    lines.append(cur)
    asc, desc = f.getmetrics()
    lh = int((asc + desc) * 1.08)
    tw = int(max(d.textlength(l, font=f) for l in lines))
    bw, bh = tw + 72, lh * len(lines) + 48
    im = Image.new('RGBA', (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=26, fill=CARD_BG + (242,))
    for i, l in enumerate(lines):
        d.text(((bw - d.textlength(l, font=f)) / 2, 24 + i * lh), l, font=f, fill=(255, 255, 255, 255))
    return im


CARD_BG = (18, 18, 20)


def paste(frame, patch_rgb, patch_a, x, y):
    h, w = patch_a.shape[:2]
    x0, y0 = max(0, x), max(0, y); x1, y1 = min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    a = patch_a[y0 - y:y1 - y, x0 - x:x1 - x, None]
    reg = frame[y0:y1, x0:x1].astype(np.float32)
    frame[y0:y1, x0:x1] = (reg * (1 - a) + patch_rgb[y0 - y:y1 - y, x0 - x:x1 - x] * a).astype(np.uint8)


def split_patch(im):
    arr = np.asarray(im).astype(np.float32)
    return arr[:, :, :3], arr[:, :, 3] / 255.0


def caption_groups(items, words_by_clip, fixes):
    """[{t0, t1 (output s), text, words: [[t0, t1, w]]}] : 1-4 words, never across a cut, gone when the voice is."""
    G = []
    for it in items:
        s = it['seg']
        ws = [w for w in (s.get('words') or words_by_clip[s['clip']]) if s['t0'] - 0.05 <= (w[0] + w[1]) / 2 <= s['t1'] + 0.05]
        o0 = it['f0'] / FPS; end = (it['f0'] + it['n']) / FPS
        cur = []

        def flush():
            if cur:
                G.append(dict(t0=cur[0][0], t1=cur[-1][1], text=' '.join(w[2] for w in cur), words=list(cur)))
                cur.clear()
        for w in ws:
            txt = fixes.get(norm_word(w[2]), w[2])
            a = max(o0, o0 + w[0] - it['a']); b = min(end, o0 + w[1] - it['a'])
            if b <= a:
                continue
            if cur and (len(cur) >= 4 or len(' '.join(x[2] for x in cur)) + len(txt) > 20 or a - cur[-1][1] > 0.3):
                flush()
            cur.append([round(a, 3), round(b, 3), txt])
            if txt[-1:] in '.?!,;:':
                flush()
        flush()
    for i, g in enumerate(G):   # a group stays until the next one starts, but never more than 0.15 s past its last word
        nxt = G[i + 1]['t0'] if i + 1 < len(G) else 1e9
        g['t1'] = round(min(g['t1'] + 0.15, nxt), 3)
        g['text'] = g['text'].rstrip(',;:')
    return G


# ---------------- sound ----------------
def measure(inputs, fc=None):
    """Integrated loudness (LUFS) and true peak (dBTP) of an input (or a filter graph's output)."""
    a = list(inputs)
    if fc:
        a += ['-filter_complex', fc + ',loudnorm=print_format=json[o]', '-map', '[o]']
    else:
        a += ['-af', 'loudnorm=print_format=json']
    err = run(a + ['-vn', '-f', 'null', '-']).stderr.decode('utf8', 'replace')
    j = json.loads(err[err.rindex('{'):err.rindex('}') + 1])
    return float(j['input_i']), float(j['input_tp'])


def build_voice(items, proj, path):
    """Cut the voice to the timeline: level each phrase to the video's median, 6 ms fades at every edge."""
    cache, parts, rms = {}, [], []
    for it in items:
        c = it['seg']['clip']
        if c not in cache:
            cache[c] = read_audio(os.path.join(proj, 'raw', c), SR)
        s0 = int(round(it['a'] * SR)); need = it['n'] * SAMPLES
        p = cache[c][s0:s0 + need].copy()
        if len(p) < need:
            p = np.concatenate([p, np.zeros(need - len(p), np.float32)])
        m = voiced_mask(p[::3], 16000)
        v = p[:len(m) * 480].reshape(len(m), 480)[m] if m.any() else p.reshape(-1, 1)
        rms.append(20 * np.log10(np.sqrt((v ** 2).mean()) + 1e-9))
        parts.append(p)
    med = float(np.median(rms))
    for p, r in zip(parts, rms):
        p *= 10 ** (float(np.clip(med - r, -6, 6)) / 20)
        k = int(0.006 * SR)
        p[:k] *= np.linspace(0, 1, k); p[-k:] *= np.linspace(1, 0, k)
    a = np.clip(np.concatenate(parts), -1, 1)
    write_wav(path, a)
    return [round(float(x), 1) for x in rms], a


def write_wav(path, a):
    a = np.clip(a, -1, 1)
    with wave.open(path, 'wb') as wv:
        wv.setnchannels(1); wv.setsampwidth(2); wv.setframerate(SR)
        wv.writeframes((a * 32767).astype('<i2').tobytes())


def mux(video, voice, out, dur, music=None, music_db=-19):
    """Voice (+ quiet bed) onto the picture at -14 LUFS, true peak under -1.5 dBTP, measured on the encoded file."""
    vi, _ = measure(['-i', voice])
    ins = ['-i', video, '-i', voice]
    if music:
        mi, _ = measure(['-t', f'{dur:.2f}', '-stream_loop', '-1', '-i', music])
        g = (vi + music_db) - mi
        ins = ['-i', video, '-i', voice, '-stream_loop', '-1', '-i', music]
        graph = (f'[2:a]volume={g:.2f}dB,afade=t=in:d=0.3,afade=t=out:st={max(0, dur - 0.6):.2f}:d=0.6[m];'
                 f'[1:a]highpass=f=70[v];[v][m]amix=inputs=2:normalize=0:duration=first')
    else:
        graph = '[1:a]highpass=f=70'
    gain, info = TARGET_I - vi, None
    for _ in range(6):
        fc = f'{graph},volume={gain:.2f}dB,alimiter=limit={10 ** (-2.0 / 20):.3f}:attack=2:release=40:level=false,aresample={SR}[a]'
        r = run(['-y'] + ins + ['-filter_complex', fc, '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac',
                                '-b:a', '192k', '-ac', '2', '-t', f'{dur:.3f}', '-movflags', '+faststart', out])
        if r.returncode != 0:
            sys.exit('ffmpeg could not write the final file:\n' + r.stderr.decode('utf8', 'replace')[-800:])
        i, tp = measure(['-i', out])
        info = dict(lufs=round(i, 2), true_peak=round(tp, 2), voice_in_lufs=round(vi, 2), music=bool(music))
        if abs(i - TARGET_I) <= 0.3:
            break
        gain += (TARGET_I - i) * 1.3      # the limiter eats part of every push, so overshoot a little
    return info


# ---------------- main ----------------
def render(proj, name='edit', preview=False):
    edl = load_json(os.path.join(proj, 'work', 'edl.json'))
    if not edl:
        sys.exit('No work/edl.json: run cuts.py first.')
    clips = sorted({s['clip'] for s in edl['segments'] if s.get('keep')})
    tracks, words, infos = {}, {}, {}
    for c in clips:
        tracks[c] = load_json(work(proj, c, '.track.json')) or sys.exit(f'No face track for {c}: run track.py first.')
        words[c] = load_json(work(proj, c, '.words.json')) or []
    items, total = plan_timeline(edl, tracks)
    dur = total / FPS
    for it in items:
        it['crop'] = crop_for(it, tracks[it['seg']['clip']])

    # captions (the word timeline is built even with captions off: the effects are tied to it)
    fixes = {norm_word(k): v for k, v in (edl.get('caption_fixes') or {}).items()}
    style = edl.get('captions', 'soft')
    groups = caption_groups(items, words, fixes)
    faces = [face_out(it['crop']) for it in items]
    fxd = load_json(os.path.join(proj, 'work', 'fx.json')) or {}
    ev, fx_bad = FX.resolve(fxd, FX.word_times(groups), dur)
    if style == 'off':
        groups = []
    endc = ev['end']

    def face_at(t):
        for it, fo in zip(items, faces):
            if it['f0'] / FPS <= t < (it['f0'] + it['n']) / FPS:
                return fo
        return None

    def full_at(t):
        return (endc and endc['t0'] <= t < endc['t1']) or any(c.get('full') and c['t0'] <= t < c['t1'] for c in ev['cards'])
    caps = []
    for g in groups:
        pop = style == 'pop'
        size = {'pop': 76, 'soft': 54}.get(style, 56)
        txt = g['text'].upper() if pop else g['text']
        if style == 'soft':
            txt = re.sub(r"[^\w'’%$?& -]", '', txt).lower().strip() or txt
        patches = None
        while True:
            im = text_patch(txt, size, style != 'soft', stroke=4 if style == 'soft' else 5)
            if im.width <= 760 or size <= 36:
                break
            size -= 4
        if pop:
            patches = [split_patch(text_patch(txt, size, True, hi=i)) for i in range(len(g['words']))]
        mid = (g['t0'] + g['t1']) / 2
        fo = None if full_at(mid) else face_at(mid)
        y = CAP_Y - im.height // 2
        if fo and fo[3] + 16 > y:
            y = int(min(fo[3] + 16, SAFE_Y1 - im.height))
        x = (W - im.width) // 2
        caps.append(dict(t0=g['t0'], t1=g['t1'], text=g['text'], words=g['words'], box=[x, y, x + im.width, y + im.height],
                         _p=split_patch(im), _pp=patches, on_face=bool(fo and y < fo[3])))

    # side cards: place each beside the face it shares the screen with
    cards = []
    side = 'L'
    for c in ev['cards']:
        if c.get('type') == 'clip' and c.get('full'):
            c['box'] = [0, 0, W, H]; cards.append(c); continue
        fs = [f for f in (face_at(c['t0'] + 0.05), face_at((c['t0'] + c['t1']) / 2), face_at(max(c['t0'], c['t1'] - 0.05))) if f]
        face = [min(f[0] for f in fs), min(f[1] for f in fs), max(f[2] for f in fs), max(f[3] for f in fs)] if fs else None
        got = FX.place(face, wide=c.get('type') == 'clip', prefer=c.get('side') or side)
        if got is None:
            fx_bad.append(f'{c.get("type")} card at "{c.get("at")}" (no room beside the face at {c["t0"]:.1f} s)'); continue
        box, used = got
        side = 'R' if used == 'L' else 'L'                                  # the next card goes on the other side
        c['box'] = box; c['side'] = used
        c['on_face'] = bool(face and box[0] < face[2] and box[2] > face[0] and box[1] < face[3] and box[3] > face[1])
        cards.append(c)
    for c in cards:
        if c.get('type') == 'clip':
            f = c.get('file', '')
            cand = [f if os.path.isabs(f) else os.path.join(proj, f)]
            c['_src'] = next((x for x in cand if os.path.exists(x)), None)
            if not c['_src']:
                fx_bad.append(f'clip "{f}" not found'); c['_dead'] = True
    cards = [c for c in cards if not c.get('_dead')]

    # end card: lower third, under the chin of whoever is on screen while it shows
    if endc:
        fs = [f for f in (face_at(endc['t0'] + 0.05), face_at((endc['t0'] + endc['t1']) / 2), face_at(max(endc['t0'], endc['t1'] - 0.1))) if f]
        face = [min(f[0] for f in fs), min(f[1] for f in fs), max(f[2] for f in fs), max(f[3] for f in fs)] if fs else None
        endc['box'], endc['_k'], endc['on_face'] = FX.place_end(endc, face)

    # hook card
    card = None
    if (edl.get('hook_text') or '').strip():
        fo = faces[0]
        top = fo[1] if fo else 700
        for size in (62, 56, 50, 44):
            im = card_patch(edl['hook_text'].strip(), size, SAFE_X1 - SAFE_X0)
            if top - 28 - im.height >= SAFE_Y0:
                break
        y = int(max(SAFE_Y0, top - 28 - im.height))
        x = int((SAFE_X0 + SAFE_X1 - im.width) // 2)
        card = dict(t0=0.0, t1=round(min(dur, float(edl.get('hook_seconds', 2.8))), 2), text=edl['hook_text'].strip(),
                    box=[x, y, x + im.width, y + im.height], _p=split_patch(im), on_face=bool(fo and y + im.height > fo[1]))

    # look: one colour table per phrase, from a small frame of its middle
    look = dict(dict(match=True, lift=True, warm=0.0), **(fxd.get('look') or {}))
    samples = []
    for it in items:
        c, tr = it['crop'], tracks[it['seg']['clip']]
        m = len(c['xs']) // 2
        cw, ch = even(c['cw']), even(c['ch'])
        x0 = int(min(max(0, round(c['xs'][m])), tr['w'] - cw)); y0 = int(min(max(0, round(c['ys'][m])), tr['h'] - ch))
        g = read_frames(os.path.join(proj, 'raw', it['seg']['clip']), f'{sdr_chain(tr)}crop={cw}:{ch}:{x0}:{y0},scale=270:480',
                        270, 480, ss=it['a'] + it['n'] / FPS / 2, t=0.2)
        fr = next(g, None); g.close()
        fo = face_out(c)
        samples.append((fr, [v / 4 for v in fo] if fo else None))
    luts = FX.look_luts(samples, look)
    cut_times = [it['f0'] / FPS for it in items[1:]]
    snap = fxd.get('snap', True)

    # picture
    os.makedirs(os.path.join(proj, 'out'), exist_ok=True)
    vid = os.path.join(proj, 'work', name + '.video.mp4')
    ow, oh = (540, 960) if preview else (W, H)
    enc = subprocess.Popen([FFMPEG, '-nostdin', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
                            '-r', str(FPS), '-i', '-', '-an', '-vf', f'scale={ow}:{oh}', '-c:v', 'libx264',
                            '-preset', 'ultrafast' if preview else 'medium', '-crf', '26' if preview else '18',
                            '-pix_fmt', 'yuv420p', '-threads', os.environ.get('EDIT_THREADS', '4'), vid], stdin=subprocess.PIPE)
    import cv2
    gi = 0
    clipgen = {}

    def clip_frame(c, t):
        """The b-roll frame for a clip card at output time t (read once, in order)."""
        k = id(c)
        if k not in clipgen:
            sw = 1080 if c.get('full') else 540
            info = __import__('common').probe(c['_src'])
            sh = int(round(info['h'] * sw / info['w'] / 2)) * 2
            clipgen[k] = [read_frames(c['_src'], f'fps={FPS},scale={sw}:{sh}', sw, sh, ss=float(c.get('in', 0)),
                                      t=c['t1'] - c['t0'] + 0.5), None]
        g = clipgen[k]
        fr = next(g[0], None)
        if fr is not None:
            g[1] = fr
        return g[1]

    for idx, it in enumerate(items):
        c, tr = it['crop'], tracks[it['seg']['clip']]
        src = os.path.join(proj, 'raw', it['seg']['clip'])
        pre = sdr_chain(tr)
        cw, ch = even(c['cw']), even(c['ch'])
        fo = faces[idx]
        centre = ((fo[0] + fo[2]) / 2, (fo[1] + fo[3]) / 2) if fo else (W / 2, H * FACE_Y)
        if c['mode'] == 'follow':
            ux0, uy0 = int(c['xs'].min()), int(c['ys'].min())
            uw = even(min(tr['w'] - ux0, int(c['xs'].max()) + cw + 2 - ux0)); uh = even(min(tr['h'] - uy0, int(c['ys'].max()) + ch + 2 - uy0))
            vf = f'{pre}fps={FPS},crop={uw}:{uh}:{ux0}:{uy0}'
            fw, fh = uw, uh
        else:
            x0 = int(min(max(0, round(c['xs'][0])), tr['w'] - cw)); y0 = int(min(max(0, round(c['ys'][0])), tr['h'] - ch))
            vf = f'{pre}fps={FPS},crop={cw}:{ch}:{x0}:{y0},scale={W}:{H}:flags=lanczos'
            fw, fh = W, H
        k, last = 0, None
        gen = read_frames(src, vf, fw, fh, ss=it['a'], t=it['n'] / FPS + 0.5)
        while k < it['n']:
            fr = next(gen, None)
            if fr is None:
                if last is None:
                    sys.exit(f'ffmpeg gave no picture for {it["seg"]["clip"]} at {it["a"]:.2f} s')
                fr = last
            if c['mode'] == 'follow':
                xx = int(min(max(0, round(c['xs'][k] - ux0)), fw - cw)); yy = int(min(max(0, round(c['ys'][k] - uy0)), fh - ch))
                fr = cv2.resize(fr[yy:yy + ch, xx:xx + cw], (W, H), interpolation=cv2.INTER_CUBIC)
            else:
                fr = fr.copy()
            last = fr
            t = gi / FPS
            fr = FX.apply_lut(fr, luts[idx])
            fr = FX.apply_zoom(fr, FX.zoom_at(t, ev, cut_times, snap), *centre)
            fr = FX.pop_overlay(np.ascontiguousarray(fr), t, ev, centre)
            for cd in cards:
                if not (cd['t0'] <= t < cd['t1']):
                    continue
                if cd.get('full'):
                    cf = clip_frame(cd, t)
                    if cf is not None:
                        ih, iw = cf.shape[:2]
                        if iw / ih > 0.75:                   # a wide clip (a screen recording): whole width readable,
                            sm = cv2.resize(cf, (max(2, iw // 8), max(2, ih // 8)))  # over a dark blur of itself
                            sc = max(W / sm.shape[1], H / sm.shape[0])
                            bg = cv2.resize(cv2.GaussianBlur(sm, (0, 0), 3), (int(sm.shape[1] * sc + 1), int(sm.shape[0] * sc + 1)))
                            yy0 = (bg.shape[0] - H) // 2; xx0 = (bg.shape[1] - W) // 2
                            out_ = (bg[yy0:yy0 + H, xx0:xx0 + W] * 0.45).astype(np.uint8)
                            fh_ = int(ih * W / iw) // 2 * 2
                            top = int(H * 0.42 - fh_ / 2)
                            out_[top:top + fh_] = cv2.resize(cf, (W, fh_), interpolation=cv2.INTER_AREA)
                            fr = np.ascontiguousarray(out_)
                        else:                                # a tall clip fills the frame
                            sc = max(W / iw, H / ih)
                            big = cv2.resize(cf, (int(iw * sc + 1), int(ih * sc + 1)))
                            yy0 = (big.shape[0] - H) // 2; xx0 = (big.shape[1] - W) // 2
                            fr = np.ascontiguousarray(big[yy0:yy0 + H, xx0:xx0 + W])
                    continue
                sc_, al_ = FX.card_alpha_scale(cd, t)
                if al_ <= 0:
                    continue
                bx0, by0, bx1, by1 = cd['box']
                patch = FX.draw_card(cd, bx1 - bx0, by1 - by0, t - cd['t0'],
                                     clip_frame(cd, t) if cd.get('type') == 'clip' else None)
                if sc_ != 1.0:
                    pw, ph = max(2, int(patch.width * sc_)), max(2, int(patch.height * sc_))
                    patch = patch.resize((pw, ph))
                px = int((bx0 + bx1) / 2 - patch.width / 2); py = int((by0 + by1) / 2 - patch.height / 2)
                rgb, al = split_patch(patch)
                paste(fr, rgb, al * al_, px, py)
            ea = FX.end_alpha(endc, t)
            if ea > 0:
                rgb, al = split_patch(FX.draw_end(endc, t, endc['_k']))
                rise = int(30 * (1 - FX.ease((t - endc['t0']) / 0.3)))
                paste(fr, rgb, al * ea, endc['box'][0], endc['box'][1] + rise)
            for cp in caps:
                if endc and endc['t0'] <= t < endc['t1']:
                    break                                                    # the end card carries the words now
                if cp['t0'] <= t < cp['t1']:
                    rgb, al = cp['_p']
                    if cp['_pp']:
                        act = [i for i, w in enumerate(cp['words']) if w[0] <= t]
                        rgb, al = cp['_pp'][act[-1] if act else 0]
                    paste(fr, rgb, al, cp['box'][0], cp['box'][1])
                    break
            if card and t < card['t1']:
                rgb, al = card['_p']
                slide = int(24 * (1 - min(1, gi / 6)) ** 2)                       # it moves in the first 0.2 s
                fade = min(1.0, (card['t1'] - t) / 0.2)
                paste(fr, rgb, al * fade, card['box'][0], card['box'][1] + slide)
            enc.stdin.write(np.ascontiguousarray(fr).tobytes())
            k += 1; gi += 1
        gen.close()
    for g in clipgen.values():
        g[0].close()
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit('The video encoder failed.')

    # sound: the voice stem (what the silence check reads), then the same with a soft pop under each card
    voice = os.path.join(proj, 'work', name + '.voice.wav')
    levels, va = build_voice(items, proj, voice)
    # rule S5: no sound on every change. Default: one soft swish as the end card comes in (a real scene change).
    # "sfx": "cards" adds a soft pop under each card and pop; "sfx": false is silent.
    sfx = fxd.get('sfx', True)
    sfx_on = bool(sfx)
    mixv = voice
    hits = ([(endc['t0'], 'swish')] if endc else [])
    if sfx == 'cards':
        hits += [(c['t0'], 'pop') for c in cards] + [(p['t'], 'pop') for p in ev['pop']]
    if sfx_on and hits:
        peak = float(np.percentile(np.abs(va), 99.5)) or 0.3
        mixa = va.copy()
        for t0, kind in hits:
            snd = FX.pop_sound(SR, kind) * peak * (0.22 if kind == 'pop' else 0.12)
            i0 = int(max(0, t0 - 0.02) * SR); i1 = min(len(mixa), i0 + len(snd))
            mixa[i0:i1] += snd[:i1 - i0]
        mixv = os.path.join(proj, 'work', name + '.voice+sfx.wav')
        write_wav(mixv, mixa)
    music = edl.get('music')
    if music and not os.path.isabs(music):   # relative to the project folder, else to the kit folder
        music = next((c for c in (os.path.join(proj, music), os.path.join(os.path.dirname(HERE), music)) if os.path.exists(c)),
                     os.path.join(proj, music))
    if music and not os.path.exists(music):
        print(f'WARNING: music file {music} not found; rendering with no music.'); music = None
    out = os.path.join(proj, 'out', name + '.mp4')
    sound = mux(vid, mixv, out, dur, music, float(edl.get('music_db', -19)))
    sound['sfx'] = len(hits) if sfx_on else 0

    strip = lambda d: {k: v for k, v in d.items() if not k.startswith('_')}
    layout = dict(name=name, file=out, voice_stem=voice, size=[ow, oh], fps=FPS, duration=round(dur, 3), cuts=len(items) - 1, preview=preview,
                  segments=[dict(id=it['seg']['id'], clip=it['seg']['clip'], out_t0=round(it['f0'] / FPS, 3),
                                 out_t1=round((it['f0'] + it['n']) / FPS, 3), src_t0=round(it['a'], 3),
                                 src_t1=round(it['a'] + it['n'] / FPS, 3), zoom=it['crop']['zoom'], mode=it['crop']['mode'],
                                 face=[round(v) for v in fo] if fo else None, text=it['seg']['text'], voice_db=lv)
                            for it, fo, lv in zip(items, faces, levels)],
                  captions=[strip(c) for c in caps], card=strip(card) if card else None, sound=sound,
                  holds=edl.get('holds', []), caption_style=style,
                  fx=dict(cards=[strip(c) for c in cards], end=strip(endc) if endc else None, punch=ev['punch'], pop=ev['pop'], look=look, snap=snap,
                          not_placed=fx_bad),
                  fullscreen=[[c['t0'], c['t1']] for c in cards if c.get('full')])
    save_json(os.path.join(proj, 'out', name + '.layout.json'), layout)
    print(f'{out}: {dur:.2f} s, {len(items)} phrases, {len(items) - 1} cuts, {len(caps)} captions, '
          f'hook card {"yes" if card else "NO (set hook_text in work/edl.json)"}, {len(cards)} side cards, '
          f'end card {"yes" if endc else "no"}, {sound["lufs"]} LUFS / {sound["true_peak"]} dBTP')
    for b in fx_bad:
        print(f'  WARNING effect not placed: {b}. Fix work/fx.json (the words must be ones the video says).')
    small = [it['seg']['id'] for it, fo in zip(items, faces) if fo and (fo[3] - fo[1]) / H < 0.22 and it['seg'].get('frame') != 'wide']
    if small:
        print(f'  NOTE phrases {small}: the face is under 22% of the frame (the source has too few pixels to go closer, or a zoom was set).')
    for it in items:
        if it['crop']['mode'].startswith('centre'):
            print(f'  WARNING phrase {it["seg"]["id"]}: no face found, cropped to the centre. Look at the frames.')
    if card and card['on_face']:
        print('  WARNING: the hook card touches the face (no room above the head in this framing). Shorten the hook text.')
    return out


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    name = sys.argv[sys.argv.index('--name') + 1] if '--name' in sys.argv else 'edit'
    render(project_dir(sys.argv[1]), name, '--preview' in sys.argv)


if __name__ == '__main__':
    main()
