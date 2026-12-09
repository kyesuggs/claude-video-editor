"""Effects layer: side cards that pop in beside the speaker, b-roll clips, emphasis punch-ins, the pop, the end
comment card, and the colour match. Everything is drawn in code from generic templates; nothing here is anyone's brand.

Claude writes work/fx.json for each video from what is SAID (never invent a number the speaker did not say):

{
  "look":  {"match": true, "lift": true, "warm": 0.0},          colour match between takes + brighter face (default on)
  "snap":  true,                                                every cut lands with a quick zoom settle (default on)
  "punch": [{"at": "viral"}],                                   zoom bump on an emphasis word
  "pop":   [{"at": "like this", "nth": 3, "style": "glitch"}],  zoom snap + "glitch" (colour split, torn bands; use it on
                                                                the hook beat) or "ring" (flash + ring); once or twice a video
  "cards": [                                                    side cards, each tied to the words that say it
    {"type": "stat",  "at": "five weeks", "big": "5 weeks", "label": "building it"},
    {"type": "gauge", "at": "rates every", "pct": 82, "label": "chance to go viral"},
    {"type": "day",   "at": "seven days", "n": 7, "big": "43,124", "label": "views"},
    {"type": "list",  "at": "it learns", "title": "It learns", "items": ["hook", "view rate", "comments"]},
    {"type": "doc",   "at": "script maker", "title": "Script"},
    {"type": "icon",  "at": "videos", "icon": "play", "label": "every video"},
    {"type": "clip",  "at": "my screen", "file": "broll/screen.mp4", "in": 0.0, "full": false}
                                                                b-roll from the project's broll/ folder: a framed panel
                                                                beside the face, or "full": true for a full-screen insert
  ],
  "end":   {"keyword": "EDITOR", "at": "comment", "title": "Comment", "line": "and I'll send it to you"}
                                                                lower-third card under the chin; the face stays visible
}

"at" is the word or words where the thing appears (matched against the heard words, "nth" picks the 2nd/3rd time).
A card stays until "until" (a later word), or "hold" seconds (default 2.6), and always leaves before the next one.
Cards alternate sides (left, right, left...) unless one sets "side": "L" or "R".
Icons: play phone chart calendar browser clock check chat money idea user mail."""
import math, os, re
import numpy as np
from PIL import Image, ImageDraw
from common import font, norm_word, read_frames, W, H, FPS, SAFE_X0, SAFE_X1, SAFE_Y0, SAFE_Y1, BUTTONS_Y

BG = (20, 20, 24)
GREY = (150, 152, 162)
WHITE = (255, 255, 255)
ACCENT = (255, 214, 10)
GREEN = (52, 199, 89)
POP_IN, POP_OUT = 0.24, 0.16


def ease(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def back(x, s=1.7):
    x = min(1.0, max(0.0, x)) - 1
    return x * x * ((s + 1) * x + s) + 1


# ---------------- finding the words ----------------
def word_times(groups):
    """Every caption word in output time: [(t0, t1, normalised)]."""
    return [(w[0], w[1], norm_word(w[2])) for g in groups for w in g['words']]


def find(words, phrase, nth=1, after=0.0):
    """Output time (start, end) of the nth time the phrase is said after `after`, or None."""
    want = [norm_word(x) for x in re.findall(r"[\w'’%$]+", str(phrase))]
    want = [x for x in want if x]
    if not want:
        return None
    hits = []
    for i in range(len(words) - len(want) + 1):
        if words[i][0] >= after - 1e-6 and all(words[i + k][2] == want[k] for k in range(len(want))):
            hits.append((words[i][0], words[i + len(want) - 1][1]))
    return hits[nth - 1] if len(hits) >= nth else None


def resolve(fx, words, dur):
    """fx.json -> timed events. Returns (events, problems): problems are fx entries whose words were not heard."""
    ev, bad = dict(cards=[], punch=[], pop=[], end=None), []
    for k in ('punch', 'pop'):
        for p in fx.get(k) or []:
            hit = find(words, p.get('at', ''), int(p.get('nth', 1)))
            if hit:
                ev[k].append(dict(p, t=hit[0]))
            else:
                bad.append(f'{k} at "{p.get("at")}"')
    end = fx.get('end')
    if end and end.get('keyword'):
        hit = find(words, end.get('at', 'comment'), int(end.get('nth', 1)))
        if not hit:   # fall back to the last time "comment" is said, else the last 3 s
            hits = [w for w in words if w[2] == 'comment']
            hit = (hits[-1][0], hits[-1][1]) if hits else (max(0.0, dur - 3.0), dur)
            if not hits:
                bad.append(f'end card at "{end.get("at")}" (not heard: shown for the last 3 s)')
        t0 = max(0.0, hit[0] - 0.15)
        kw = find(words, end['keyword'], 1, after=t0)
        ev['end'] = dict(end, t0=t0, t1=dur if not end.get('until') else (find(words, end['until'], 1, t0) or (0, dur))[0],
                         type_at=(kw[0] if kw else t0 + 0.6))
    for c in fx.get('cards') or []:
        hit = find(words, c.get('at', ''), int(c.get('nth', 1)))
        if not hit:
            bad.append(f'{c.get("type", "card")} card at "{c.get("at")}"'); continue
        t0 = max(0.0, hit[0] - 0.1)
        t1 = None
        if c.get('until'):
            u = find(words, c['until'], 1, after=hit[1])
            t1 = u[0] if u else None
        t1 = t1 or t0 + float(c.get('hold', 2.6))
        ev['cards'].append(dict(c, t0=round(t0, 3), t1=round(t1, 3)))
    ev['cards'].sort(key=lambda c: c['t0'])
    for a, b in zip(ev['cards'], ev['cards'][1:]):
        a['t1'] = round(min(a['t1'], b['t0'] - 0.05), 3)
    stop = ev['end']['t0'] if ev['end'] else dur
    ev['cards'] = [c for c in ev['cards'] if c['t0'] < stop - 0.4]
    for c in ev['cards']:
        c['t1'] = round(min(c['t1'], stop, dur), 3)
    return ev, bad


# ---------------- placing a side card ----------------


def place(face, wide=False, prefer=None, cw=360, min_w=230):
    """(box, side) for a card beside the face, or None if there is no room.
    prefer 'L' or 'R' alternates the side; the other side is tried next. First at cheek height, clear of the hair;
    if the head fills too much width, lower, beside the chin over the shoulder; last, a smaller card.
    Above BUTTONS_Y a right-side card may reach the frame edge (the app buttons sit lower)."""
    want = 470 if wide else cw
    ratio = 0.78 if wide else 1.2
    if face is None:
        side = prefer or 'L'
        w = want; h = int(w * ratio); y0 = SAFE_Y0 + 140
        x0 = 24 if side == 'L' else W - 24 - w
        return [x0, y0, x0 + w, y0 + h], side
    fx0, fy0, fx1, fy1 = face
    fw, fh = fx1 - fx0, fy1 - fy0
    order = [prefer, 'R' if prefer == 'L' else 'L'] if prefer else ['L', 'R']
    for lo in (min_w, 190):
        for pad, top in ((0.10 * fw, fy0 + 0.05 * fh), (0.02 * fw, fy1 - 0.05 * fh)):
            for side in order:
                if side == 'L':
                    x1 = int(fx0 - pad - 14); room = x1 - 24
                else:
                    x0 = int(fx1 + pad + 14)
                w = want
                for _ in range(2):                                   # the right edge depends on how low the card sits
                    h = int(w * ratio)
                    y0 = int(min(max(SAFE_Y0 + 20, top), SAFE_Y1 - h - 140))
                    if side == 'R':
                        room = (W - 24 if y0 + h <= BUTTONS_Y else SAFE_X1 + 60) - x0
                    w = int(min(want, room))
                if w < lo:
                    continue
                h = int(w * ratio)
                y0 = int(min(max(SAFE_Y0 + 20, top), SAFE_Y1 - h - 140))
                if side == 'L':
                    return [x1 - w, y0, x1, y0 + h], side
                return [x0, y0, x0 + w, y0 + h], side
    return None


# ---------------- drawing ----------------
def _base(w, h):
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = int(w * 0.11)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=BG + (240,), outline=(255, 255, 255, 34), width=2)
    return im, d


def _fit(d, text, size, max_w, bold=True):
    while size > 12:
        f = font(size, bold)
        if d.textlength(text, font=f) <= max_w:
            return f
        size -= 2
    return font(size, bold)


def _centre(d, text, y, w, f, fill):
    d.text(((w - d.textlength(text, font=f)) / 2, y), text, font=f, fill=fill + (255,))


def icon(d, kind, cx, cy, s, col=WHITE):
    """A plain line icon, s = half size."""
    lw = max(3, int(s * 0.12)); c = col + (255,)
    box = [cx - s, cy - s, cx + s, cy + s]
    if kind == 'play':
        d.rounded_rectangle(box, radius=int(s * 0.3), outline=c, width=lw)
        d.polygon([(cx - s * 0.3, cy - s * 0.42), (cx - s * 0.3, cy + s * 0.42), (cx + s * 0.45, cy)], fill=c)
    elif kind == 'phone':
        d.rounded_rectangle([cx - s * 0.55, cy - s, cx + s * 0.55, cy + s], radius=int(s * 0.22), outline=c, width=lw)
        d.ellipse([cx - lw, cy + s * 0.72 - lw, cx + lw, cy + s * 0.72 + lw], fill=c)
    elif kind == 'chart':
        for i, hh in enumerate((0.45, 0.8, 1.3, 1.8)):
            x = cx - s + i * s * 0.55
            d.rectangle([x, cy + s - hh * s, x + s * 0.38, cy + s], fill=(GREEN if i == 3 else col) + (255,))
    elif kind == 'calendar':
        d.rounded_rectangle(box, radius=int(s * 0.2), outline=c, width=lw)
        d.rectangle([cx - s, cy - s, cx + s, cy - s * 0.45], fill=(235, 64, 52, 255))
    elif kind == 'browser':
        d.rounded_rectangle(box, radius=int(s * 0.18), outline=c, width=lw)
        d.line([cx - s, cy - s * 0.5, cx + s, cy - s * 0.5], fill=c, width=lw)
        for k in range(3):
            d.ellipse([cx - s * 0.85 + k * s * 0.22, cy - s * 0.82, cx - s * 0.72 + k * s * 0.22, cy - s * 0.69], fill=c)
        for k, ww in enumerate((1.3, 1.0, 1.5)):
            y = cy - s * 0.15 + k * s * 0.36
            d.line([cx - s * 0.7, y, cx - s * 0.7 + ww * s, y], fill=GREY + (255,), width=lw)
    elif kind == 'clock':
        d.ellipse(box, outline=c, width=lw)
        d.line([cx, cy, cx, cy - s * 0.6], fill=c, width=lw); d.line([cx, cy, cx + s * 0.45, cy], fill=c, width=lw)
    elif kind == 'check':
        d.ellipse(box, fill=GREEN + (255,))
        d.line([cx - s * 0.45, cy, cx - s * 0.1, cy + s * 0.38, cx + s * 0.5, cy - s * 0.35], fill=WHITE + (255,), width=lw + 2)
    elif kind == 'chat':
        d.rounded_rectangle([cx - s, cy - s * 0.75, cx + s, cy + s * 0.5], radius=int(s * 0.35), outline=c, width=lw)
        d.polygon([(cx - s * 0.5, cy + s * 0.45), (cx - s * 0.6, cy + s), (cx - s * 0.1, cy + s * 0.48)], fill=c)
    elif kind == 'money':
        d.ellipse(box, outline=GREEN + (255,), width=lw)
        f = font(int(s * 1.2)); _w = d.textlength('$', font=f)
        d.text((cx - _w / 2, cy - s * 0.78), '$', font=f, fill=GREEN + (255,))
    elif kind == 'idea':
        d.ellipse([cx - s * 0.7, cy - s, cx + s * 0.7, cy + s * 0.4], outline=ACCENT + (255,), width=lw)
        d.rectangle([cx - s * 0.3, cy + s * 0.5, cx + s * 0.3, cy + s * 0.85], fill=ACCENT + (255,))
    elif kind == 'user':
        d.ellipse([cx - s * 0.42, cy - s, cx + s * 0.42, cy - s * 0.16], outline=c, width=lw)
        d.arc([cx - s * 0.9, cy, cx + s * 0.9, cy + s * 1.7], 180, 360, fill=c, width=lw)
    elif kind == 'mail':
        d.rounded_rectangle([cx - s, cy - s * 0.7, cx + s, cy + s * 0.7], radius=int(s * 0.12), outline=c, width=lw)
        d.line([cx - s, cy - s * 0.7, cx, cy + s * 0.1, cx + s, cy - s * 0.7], fill=c, width=lw)
    else:
        d.ellipse(box, outline=c, width=lw)


def _num(text):
    m = re.search(r'\d[\d,]*(\.\d+)?', str(text))
    return m


def count_up(text, u):
    """'43,124 views' part way through a count from 0 (u = 0..1)."""
    m = _num(text)
    if not m:
        return str(text)
    raw = m.group(0); val = float(raw.replace(',', ''))
    cur = val * ease(u)
    dec = len(m.group(1)) - 1 if m.group(1) else 0
    s = f'{cur:,.{dec}f}' if ',' in raw else f'{cur:.{dec}f}'
    return text[:m.start()] + s + text[m.end():]


def draw_card(c, w, h, u, clip_frame=None):
    """RGBA patch of one side card at age u seconds."""
    im, d = _base(w, h)
    k = w / 300
    pad = int(26 * k)
    t = c.get('type', 'stat')
    lab = c.get('label') or ''
    if t == 'stat':
        top = c.get('title') or ''
        if top:
            f = _fit(d, top, int(34 * k), w - 2 * pad, False); _centre(d, top, int(34 * k), w, f, GREY)
        big = count_up(str(c.get('big', '')), u / 0.7)
        f = _fit(d, str(c.get('big', '')), int(84 * k), w - 2 * pad)
        _centre(d, big, int(h * 0.36), w, f, ACCENT if c.get('accent', True) else WHITE)
        if lab:
            f = _fit(d, lab, int(36 * k), w - 2 * pad, False); _centre(d, lab, int(h * 0.68), w, f, WHITE)
    elif t == 'gauge':
        pct = float(c.get('pct', 0)); cur = pct * ease(u / 0.8)
        r = int(w * 0.32); cx, cy = w // 2, int(h * 0.42)
        d.arc([cx - r, cy - r, cx + r, cy + r], 135, 405, fill=(60, 62, 70, 255), width=int(18 * k))
        d.arc([cx - r, cy - r, cx + r, cy + r], 135, 135 + 270 * cur / 100, fill=GREEN + (255,), width=int(18 * k))
        f = font(int(66 * k)); _centre(d, f'{cur:.0f}%', cy - int(40 * k), w, f, WHITE)
        if lab:
            f = _fit(d, lab, int(36 * k), w - 2 * pad); _centre(d, lab, cy + r - int(8 * k), w, f, WHITE)
    elif t == 'day':
        n = str(c.get('n', ''))
        cx, s = w // 2, int(54 * k); cy = int(h * 0.27)
        d.rounded_rectangle([cx - s, cy - s, cx + s, cy + s], radius=int(14 * k), fill=WHITE + (255,))
        d.rectangle([cx - s, cy - s, cx + s, cy - s + int(26 * k)], fill=(235, 64, 52, 255))
        f = font(int(62 * k)); _centre(d, n, cy - s + int(28 * k), w, f, (20, 20, 24))
        f = font(int(34 * k)); _centre(d, f'Day {n}', cy + s + int(12 * k), w, f, WHITE)
        if c.get('big'):
            big = count_up(str(c['big']), u / 0.9)
            f = _fit(d, str(c['big']) + ' ^', int(54 * k), w - 2 * pad)
            bw = d.textlength(big, font=f); x = (w - bw - 30 * k) / 2
            d.text((x, int(h * 0.62)), big, font=f, fill=WHITE + (255,))
            ax = x + bw + 8 * k; ay = int(h * 0.62) + 12 * k
            d.polygon([(ax, ay + 30 * k), (ax + 22 * k, ay + 30 * k), (ax + 11 * k, ay + 8 * k)], fill=GREEN + (255,))
        if lab:
            f = _fit(d, lab, int(34 * k), w - 2 * pad, False); _centre(d, lab, int(h * 0.84), w, f, GREY)
    elif t == 'list':
        title = c.get('title') or ''
        y = pad
        if title:
            f = _fit(d, title, int(40 * k), w - 2 * pad); d.text((pad, y), title, font=f, fill=WHITE + (255,)); y += int(62 * k)
        items = c.get('items') or []
        step = float(c.get('step', 0.45))
        lh = int(min(76 * k, (h - y - pad) / max(1, len(items))))
        for i, it in enumerate(items):
            if u < 0.15 + i * step:
                break
            s = int(lh * 0.28)
            icon(d, 'check', pad + s, y + lh // 2, s)
            f = _fit(d, it, int(34 * k), w - 2 * pad - 2 * s - int(14 * k))
            d.text((pad + 2 * s + int(14 * k), y + lh // 2 - int(21 * k)), it, font=f, fill=WHITE + (255,))
            y += lh
    elif t == 'doc':
        title = c.get('title') or 'Notes'
        f = _fit(d, title, int(40 * k), w - 2 * pad); d.text((pad, pad), title, font=f, fill=WHITE + (255,))
        d.line([pad, pad + int(50 * k), w - pad, pad + int(50 * k)], fill=(255, 255, 255, 40), width=2)
        n = 7; done = ease(u / 1.6) * n
        for i in range(n):
            frac = min(1.0, max(0.0, done - i))
            if frac <= 0:
                break
            ww = (w - 2 * pad) * (0.55 + 0.4 * ((i * 37) % 10) / 10) * frac
            y = pad + int(76 * k) + i * int(30 * k)
            d.rounded_rectangle([pad, y, pad + ww, y + int(12 * k)], radius=int(6 * k), fill=(200, 202, 210, 255) if i else ACCENT + (255,))
    elif t == 'icon':
        bounce = 1 + 0.12 * math.sin(min(u, 0.5) / 0.5 * math.pi)
        icon(d, c.get('icon', 'play'), w // 2, int(h * 0.42), int(70 * k * bounce))
        if lab:
            f = _fit(d, lab, int(38 * k), w - 2 * pad); _centre(d, lab, int(h * 0.74), w, f, WHITE)
    elif t == 'clip' and clip_frame is not None:
        ih, iw = clip_frame.shape[:2]
        bw, bh = w - 2 * int(10 * k), h - 2 * int(10 * k)
        sc = max(bw / iw, bh / ih)
        pic = Image.fromarray(clip_frame).resize((max(1, int(iw * sc)), max(1, int(ih * sc))))
        pic = pic.crop(((pic.width - bw) // 2, (pic.height - bh) // 2, (pic.width - bw) // 2 + bw, (pic.height - bh) // 2 + bh))
        m = Image.new('L', (bw, bh), 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, bw - 1, bh - 1], radius=int(w * 0.09), fill=255)
        im.paste(pic, (int(10 * k), int(10 * k)), m)
    return im


def card_alpha_scale(c, t):
    """(scale, alpha) of a card at output time t: pops in with an overshoot, shrinks away at the end."""
    a, b = c['t0'], c['t1']
    if t < a or t >= b:
        return 0.0, 0.0
    if t < a + POP_IN:
        x = (t - a) / POP_IN
        return 0.55 + 0.45 * back(x), min(1.0, x * 2.5)
    if t > b - POP_OUT:
        x = (b - t) / POP_OUT
        return 0.85 + 0.15 * x, x
    return 1.0, 1.0


def end_size(e, k=1.0):
    return int(860 * k), int((236 if e.get('line') else 168) * k)


def place_end(e, face):
    """(box, scale, on_face): the end card sits in the lower third, under the chin, so the face stays visible.
    It shrinks to fit between the chin and the bottom of the safe zone; centred across the frame."""
    for k in (1.0, 0.9, 0.8, 0.7):
        w, h = end_size(e, k)
        y1 = SAFE_Y1; y0 = y1 - h
        if face is None or y0 >= face[3] + 12:
            break
    x0 = (SAFE_X0 + SAFE_X1 + 60 - w) // 2
    on = bool(face and y0 < face[3] and x0 < face[2] and x0 + w > face[0])
    return [x0, y0, x0 + w, y1], k, on


def draw_end(e, t, k=1.0):
    """Lower-third end card: 'Comment' + the keyword typing into a white box, and one line under it. RGBA patch."""
    w, h = end_size(e, k)
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=int(44 * k), fill=BG + (238,), outline=(255, 255, 255, 34), width=2)
    pad = int(34 * k)
    f = font(int(64 * k)); title = e.get('title', 'Comment')
    bh = int(100 * k); by0 = pad
    d.text((pad, by0 + (bh - int(64 * k)) // 2 - int(6 * k)), title, font=f, fill=WHITE)
    bx0 = pad + int(d.textlength(title, font=f)) + int(26 * k); bx1 = w - pad
    d.rounded_rectangle([bx0, by0, bx1, by0 + bh], radius=int(26 * k), fill=WHITE)
    kw = str(e['keyword']).upper()
    shown = kw[:int(max(0, (t - e['type_at'])) / 0.07)] if t >= e['type_at'] else ''
    f2 = _fit(d, kw, int(68 * k), bx1 - bx0 - int(60 * k))
    tx = bx0 + int(28 * k)
    d.text((tx, by0 + int(12 * k)), shown, font=f2, fill=(30, 170, 80))
    if int(t * 2.5) % 2 == 0 or len(shown) < len(kw):   # the typing cursor
        cx = tx + d.textlength(shown, font=f2) + 6
        d.rectangle([cx, by0 + int(20 * k), cx + max(3, int(5 * k)), by0 + bh - int(20 * k)], fill=(30, 170, 80))
    if e.get('line'):
        f3 = _fit(d, e['line'], int(40 * k), w - 2 * pad, False)
        d.text((pad, by0 + bh + int(18 * k)), e['line'], font=f3, fill=(214, 216, 224))
    return im


def end_alpha(e, t):
    if not e or t < e['t0'] or t >= e['t1']:
        return 0.0
    return min(1.0, (t - e['t0']) / 0.12)


# ---------------- picture moves ----------------
def zoom_at(t, ev, cut_times, snap=True):
    """Extra zoom on the finished picture at time t (1.0 = none): cut snaps, emphasis punches, pops."""
    z = 1.0
    if snap:
        for c in cut_times:
            if 0 <= t - c < 0.22:
                z *= 1 + 0.06 * (1 - ease((t - c) / 0.22))
    for p in ev['punch']:
        x = (t - p['t']) / float(p.get('dur', 0.5))
        if 0 <= x < 1:
            env = math.sin(math.pi / 2 * min(1.0, x / 0.3)) if x < 0.6 else 1 - (x - 0.6) / 0.4
            z *= 1 + float(p.get('amount', 0.06)) * env
    for p in ev['pop']:
        x = (t - p['t']) / 0.3
        if 0 <= x < 1:
            z *= 1 + 0.1 * (1 - ease(x))
    return z


def apply_zoom(fr, z, cx, cy):
    if z <= 1.0005:
        return fr
    import cv2
    cw, ch = W / z, H / z
    x0 = min(max(0, cx - cw / 2), W - cw); y0 = min(max(0, cy - ch / 2), H - ch)
    M = np.float32([[z, 0, -x0 * z], [0, z, -y0 * z]])
    return cv2.warpAffine(fr, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def pop_overlay(fr, t, ev, centre):
    """The pop. style "ring" (default): a brief brightness flash and a ring growing out from the face.
    style "glitch": 0.35 s of colour split (red one way, blue the other), torn horizontal bands and a magenta/cyan
    tint that flickers frame to frame, settling to clean. Good on the hook beat."""
    import cv2
    for p in ev['pop']:
        if p.get('style') == 'glitch':
            x = (t - p['t']) / 0.35
            if not 0 <= x < 1:
                continue
            amt = 1 - ease(x)
            dx = int(34 * amt) + 2
            fr[..., 0] = np.roll(fr[..., 0], dx, axis=1)
            fr[..., 2] = np.roll(fr[..., 2], -dx, axis=1)
            fi = int(round(t * FPS))
            rng = np.random.default_rng(fi * 7919 + 13)
            for _ in range(int(7 * amt) + 1):
                y0 = int(rng.integers(0, H - 40)); y1 = min(H, y0 + int(rng.integers(18, 110)))
                fr[y0:y1] = np.roll(fr[y0:y1], int(rng.integers(-70, 71) * amt), axis=1)
            tint = np.array((255, 40, 190) if fi % 2 else (40, 230, 255), np.float32)
            a = 0.22 * amt
            fr[:] = np.clip(fr.astype(np.float32) * (1 - a) + tint * a, 0, 255).astype(np.uint8)
            continue
        x = (t - p['t']) / 0.4
        if 0 <= x < 1:
            if x < 0.35:
                fr[:] = np.clip(fr.astype(np.int16) + int(60 * (1 - x / 0.35)), 0, 255).astype(np.uint8)
            r = int(90 + 520 * ease(x)); th = max(2, int(14 * (1 - x)))
            ov = fr.copy()
            cv2.circle(ov, (int(centre[0]), int(centre[1])), r, (255, 255, 255), th, cv2.LINE_AA)
            a = 0.85 * (1 - x)
            fr[:] = cv2.addWeighted(ov, a, fr, 1 - a, 0)
    return fr


# ---------------- look ----------------
def look_luts(samples, look):
    """One 256-entry LUT per channel per segment: match each take's colour to the median take, then lift dark faces.
    samples: [(frame RGB, face box or None)] per segment."""
    if not look.get('match', True) and not look.get('lift', True) and not look.get('warm'):
        return [None] * len(samples)
    stats = []
    for fr, face in samples:
        if fr is None:
            stats.append(None); continue
        f = fr.reshape(-1, 3).astype(np.float32)
        stats.append((f.mean(0), f.std(0) + 1e-3))
    ok = [s for s in stats if s]
    if not ok:
        return [None] * len(samples)
    tm = np.median([s[0] for s in ok], 0); ts = np.median([s[1] for s in ok], 0)
    x = np.arange(256, dtype=np.float32)
    out = []
    for (fr, face), st in zip(samples, stats):
        if st is None:
            out.append(None); continue
        m, s = st
        lut = np.stack([x] * 3, 1)
        if look.get('match', True):
            g = np.clip(ts / s, 0.85, 1.18)
            lut = (lut - m) * g + tm
            lut = 0.8 * lut + 0.2 * np.stack([x] * 3, 1)   # 80% of the way: never a hard swing
        warm = float(look.get('warm', 0.0))
        if warm:
            lut[:, 0] += 8 * warm; lut[:, 2] -= 8 * warm
        lut = np.clip(lut, 0, 255)
        if look.get('lift', True) and face is not None:
            x0, y0, x1, y1 = [int(v) for v in face]
            reg = fr[max(0, y0):max(0, y1), max(0, x0):max(0, x1)]
            if reg.size:
                mapped = np.take_along_axis(lut, reg.reshape(-1, 3).astype(np.int64), 0)
                luma = float((mapped * [0.299, 0.587, 0.114]).sum(1).mean())
                target = float(look.get('face_luma', 150))
                if luma < target - 4:
                    gam = max(0.78, math.log(target / 255) / math.log(max(luma, 1) / 255))
                    lut = 255 * (lut / 255) ** gam
        out.append(np.clip(lut, 0, 255).astype(np.uint8))
    return out


def apply_lut(fr, lut):
    if lut is None:
        return fr
    import cv2
    return cv2.merge([cv2.LUT(fr[:, :, i], lut[:, i]) for i in range(3)])


# ---------------- sound ----------------
def pop_sound(sr, kind='pop'):
    """A soft UI pop made in code (no recording): a short falling tone with a fast decay."""
    n = int(sr * (0.09 if kind == 'pop' else 0.22))
    t = np.arange(n) / sr
    if kind == 'pop':
        f = 900 * np.exp(-t * 9) + 380
        a = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t * 45) * (1 - np.exp(-t * 2000))
    else:   # a soft swish for the end card: filtered noise with a rise and fall
        rng = np.random.default_rng(7)
        a = rng.standard_normal(n)
        a = np.convolve(a, np.ones(9) / 9, 'same') * np.sin(np.pi * t / t[-1]) ** 2
    return (a / (np.abs(a).max() + 1e-9)).astype(np.float32)
