#!/usr/bin/env python3
"""Step 3: plan the cuts. Reads the words and the audio of every raw clip and writes
  work/edl.json   the edit list the renderer follows (edit this file to change the edit)
  work/plan.md    the same thing as a readable table: every phrase, kept or dropped, and why

  python editor/cuts.py <project> [--keep-all]

What it does, in order:
 1. Splits each clip into phrases wherever nobody talks for more than SPLIT_GAP (measured on the audio's energy, not on
    the speech model's word times, so no word is clipped), then hears each phrase again on its own (on a long clip the
    speech model smooths a restart into clean words; alone it writes what was really said).
 2. Drops false starts and earlier takes: when a phrase starts with the same words as a later one, the later one wins.
 3. Drops phrases that are only filler ("um", "uh"). Flags a restart inside a phrase ("seven days... about seven days").
 4. With a script (projects/<name>/script.md, one line per row): flags phrases that match no script line as off-script.
    They are KEPT by default (your own wording wins over the script); you decide.
 5. Pads each kept phrase with a short breath so joins land at JOIN seconds and nothing is cut inside a word.
It never reorders. A person (or Claude) reads plan.md, flips "keep" in edl.json where the plan is wrong, then renders."""
import os, re, sys
from difflib import SequenceMatcher
from common import (project_dir, raw_clips, work, read_audio, voiced_mask, silent_spans, load_json, save_json,
                    norm_word, FPS)
from transcribe import words_of

SPLIT_GAP = 0.35   # s of no voice that ends a phrase (jump cuts only between sentences)
JOIN = 0.24        # s of quiet left at a join between two kept phrases
PAD_IN = 0.08      # s kept before the first word of a phrase
PAD_OUT = JOIN - PAD_IN
HEAD = 0.10        # s before the very first word of the video (first word must land within 0.30 s)
TAIL = 0.35        # s held after the very last word (0.10 to 1.30 s; never clip the last word)
MIN_PHRASE = 0.25  # s; shorter voiced blips with no words are noise
FILLERS = {'um', 'uh', 'uhm', 'umm', 'er', 'erm', 'hmm', 'mm', 'ah'}


def phrases_of(clip, words, a, relisten=None):
    """[{clip, t0, t1 (voice edges, s), words: [[t0, t1, w]], text}] for one clip."""
    mask = voiced_mask(a)
    dur = len(a) / 16000
    sil = [(s, e) for s, e in silent_spans(mask) if e - s > SPLIT_GAP or s <= 0.01 or e >= dur - 0.02]
    edges, prev = [], 0.0
    for s, e in sil:
        if s - prev > 0.02:
            edges.append((prev, s))
        prev = e
    if dur - prev > 0.02:
        edges.append((prev, dur))
    out = []
    for v0, v1 in edges:
        ws = [w for w in words if v0 - 0.15 <= (w[0] + w[1]) / 2 <= v1 + 0.15]
        if relisten and v1 - v0 >= MIN_PHRASE:
            # hear this phrase alone: on a long clip the speech model smooths a restart or a stutter into clean words
            a0 = max(0.0, v0 - 0.2)
            alone = [[round(w[0] + a0, 2), round(w[1] + a0, 2), w[2]] for w in relisten(clip, a0, v1 - a0 + 0.2)]
            if alone or not ws:
                ws = alone
        out.append(dict(clip=os.path.basename(clip), t0=round(v0, 2), t1=round(v1, 2), words=ws,
                        text=' '.join(w[2] for w in ws)))
    # a word must belong to one phrase only: give it to the phrase whose voiced run is nearest its middle
    seen = set()
    for p in out:
        keep = []
        for w in p['words']:
            k = (w[0], w[1], w[2])
            if k not in seen:
                seen.add(k); keep.append(w)
        p['words'] = keep; p['text'] = ' '.join(w[2] for w in keep)
    return [p for p in out if p['words'] or p['t1'] - p['t0'] >= MIN_PHRASE]


NUMS = dict(zip('0 1 2 3 4 5 6 7 8 9 10 11 12'.split(), 'zero one two three four five six seven eight nine ten eleven twelve'.split()))


def _norm(p):
    return [NUMS.get(norm_word(w[2]), norm_word(w[2])) for w in p['words'] if norm_word(w[2])]


def restart_inside(ws):
    """Index of the word where a repeated opening starts again ("seven days later about SEVEN days later"), or None."""
    n = len(ws)
    for i in range(n - 5):
        for j in range(i + 3, min(i + 9, n - 2)):
            if ws[i:i + 3] == ws[j:j + 3]:
                return j
    return None


def said_again(ws, o):
    """True when the short phrase `ws` is heard again, whole, near the start of the later phrase `o`."""
    if not 2 <= len(ws) <= 8 or sum(len(x) for x in ws) < 6:
        return False
    a = ' '.join(ws)
    return any(o[k:k + len(ws)] == ws or SequenceMatcher(None, a, ' '.join(o[k:k + len(ws)])).ratio() >= 0.72
               for k in range(0, 4))


def judge(phr, script):
    """Sets keep / why / flags on every phrase."""
    N = [_norm(p) for p in phr]
    for i, p in enumerate(phr):
        p['keep'], p['why'], p['flags'] = True, '', []
        ws = N[i]
        if not ws:
            p['keep'], p['why'] = False, 'no words heard (noise or a breath)'; continue
        if all(w in FILLERS for w in ws):
            p['keep'], p['why'] = False, 'only filler'; continue
        # an earlier take of something said again: same opening words as one of the next 4 phrases, or most of it repeated
        for j in range(i + 1, min(i + 5, len(phr))):
            o = N[j]
            if not o:
                continue
            k = min(3, len(ws), len(o))
            same_open = k >= 2 and ws[:k] == o[:k] and sum(len(x) for x in ws[:k]) >= 6
            r = SequenceMatcher(None, ' '.join(ws), ' '.join(o[:len(ws) + 2])).ratio()
            if (same_open and (len(ws) <= len(o) + 2)) or (len(ws) >= 3 and r >= 0.8) or said_again(ws, o):
                p['keep'], p['why'] = False, f'earlier take: said again in phrase {j + 1}'
                break
        if not p['keep']:
            continue
        r = restart_inside(ws)
        if r is not None:
            p['flags'].append(f'restart inside at "{" ".join(ws[r:r + 3])}": trim the first try (set t0 to the restart)')
        if ws[0] in FILLERS:
            p['flags'].append('starts on a filler word: trim it')
        if len(ws) <= 2 and i + 1 < len(phr):
            p['flags'].append('very short phrase: a fragment before a pause? drop it if it is a dead start')
        if script:
            best = max((SequenceMatcher(None, ' '.join(ws), ' '.join(s)).ratio() for s in script), default=0)
            p['script_match'] = round(best, 2)
            if best < 0.5:
                p['flags'].append('off-script (kept: your own wording wins; drop it if it was chatter)')
    return phr


def read_script(proj):
    p = os.path.join(proj, 'script.md')
    if not os.path.exists(p):
        return []
    rows = [re.sub(r'\[.*?\]', '', l).strip() for l in open(p, encoding='utf8')]
    return [[norm_word(w) for w in r.split() if norm_word(w)] for r in rows if r and not r.startswith('#')]


def build(proj, keep_all=False):
    phr = []
    for c in raw_clips(proj):
        words = load_json(work(proj, c, '.words.json'))
        if words is None:
            sys.exit(f'No words for {os.path.basename(c)}: run transcribe.py first.')
        phr += phrases_of(c, words, read_audio(c, 16000), None if os.environ.get('EDIT_RELISTEN') == '0' else words_of)
    phr = judge(phr, read_script(proj))
    if keep_all:
        for p in phr:
            if p['words']:
                p['keep'] = True
    segs = []
    for i, p in enumerate(phr):
        segs.append(dict(id=i + 1, clip=p['clip'], keep=p['keep'], t0=p['t0'], t1=p['t1'], text=p['text'], why=p['why'],
                         flags=p['flags'], zoom=None, words=p['words']))
    old = load_json(os.path.join(proj, 'work', 'edl.json'), {}) or {}
    edl = dict(version=1, fps=FPS, pad_in=PAD_IN, pad_out=PAD_OUT, head=HEAD, tail=TAIL,
               hook_text=old.get('hook_text', ''), hook_seconds=old.get('hook_seconds', 2.8),
               captions=old.get('captions', 'clean'), music=old.get('music'), music_db=old.get('music_db', -19),
               holds=old.get('holds', []), caption_fixes=old.get('caption_fixes', {}), segments=segs)
    return edl


def plan_md(edl):
    L = ['# Cut plan', '', 'Read every row. `keep` is what the render will use. Change it in work/edl.json.', '',
         '| # | clip | in | out | keep | words | why / flags |', '|---|---|---|---|---|---|---|']
    for s in edl['segments']:
        note = s['why'] or ''
        if s['flags']:
            note = (note + ' ' if note else '') + 'FLAG: ' + '; '.join(s['flags'])
        L.append(f"| {s['id']} | {s['clip']} | {s['t0']:.2f} | {s['t1']:.2f} | {'yes' if s['keep'] else 'NO'} | {s['text']} | {note} |")
    kept = [s for s in edl['segments'] if s['keep']]
    dur = sum(s['t1'] - s['t0'] for s in kept) + max(0, len(kept) - 1) * (edl['pad_in'] + edl['pad_out']) + edl['head'] + edl['tail']
    words = sum(len(s['text'].split()) for s in kept)
    L += ['', f'Kept {len(kept)} of {len(edl["segments"])} phrases, about {dur:.1f} s, {words} words '
              f'({words / max(dur, 1) * 60:.0f} words a minute; 160-270 is the usual range).',
          '', '## The video as it will be heard', '', ' / '.join(s['text'] for s in kept), '',
          'Read that aloud. Does it open on a hook, link to the point, state the answer plainly, and end on a real ending?']
    return '\n'.join(L) + '\n'


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    proj = project_dir(sys.argv[1])
    edl = build(proj, '--keep-all' in sys.argv)
    prev = os.path.join(proj, 'work', 'edl.json')
    if os.path.exists(prev):   # never lose hand edits: the old list is kept beside the new one
        os.replace(prev, os.path.join(proj, 'work', 'edl.prev.json'))
    save_json(os.path.join(proj, 'work', 'edl.json'), edl)
    md = plan_md(edl)
    with open(os.path.join(proj, 'work', 'plan.md'), 'w', encoding='utf8') as f:
        f.write(md)
    print(md)


if __name__ == '__main__':
    main()
