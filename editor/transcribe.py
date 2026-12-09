#!/usr/bin/env python3
"""Step 1: hear every raw clip. Writes work/<clip>.words.json = [[start, end, "word"], ...] (seconds in that clip).

  python editor/transcribe.py <project> [--force]

Speech model: faster-whisper "small", int8, on the CPU (first run downloads about 460 MB once). Change it with
EDIT_MODEL=base (faster, rougher) or EDIT_MODEL=medium (slower, better). Whisper cleans up what people say: it can
drop a stutter or a repeated word, so the cut plan also listens for restarts, and you should read the plan."""
import os, sys
from common import project_dir, raw_clips, work, read_audio, save_json, load_json

_model = None


def model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        name = os.environ.get('EDIT_MODEL', 'small')
        _model = WhisperModel(name, device='cpu', compute_type='int8', cpu_threads=int(os.environ.get('EDIT_THREADS', '4')))
    return _model


def words_of(path, ss=None, t=None):
    """[[t0, t1, word]] for a media file (or part of it). Times are relative to `ss` when given."""
    a = read_audio(path, 16000, ss, t)
    if len(a) < 1600:
        return []
    segs, _ = model().transcribe(a, word_timestamps=True, vad_filter=True, condition_on_previous_text=False,
                                 beam_size=5, language=os.environ.get('EDIT_LANG') or None)
    out = []
    for s in segs:
        for w in (s.words or []):
            txt = w.word.strip()
            if txt:
                out.append([round(float(w.start), 2), round(float(w.end), 2), txt])
    return out


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    proj = project_dir(sys.argv[1])
    clips = raw_clips(proj)
    if not clips:
        sys.exit(f'No video files in {os.path.join(proj, "raw")}. Put your raw clips there first.')
    for c in clips:
        out = work(proj, c, '.words.json')
        if '--force' not in sys.argv and os.path.exists(out) and os.path.getmtime(out) > os.path.getmtime(c):
            w = load_json(out)
        else:
            w = words_of(c)
            save_json(out, w)
        print(f'{os.path.basename(c)}: {len(w)} words: {" ".join(x[2] for x in w)[:160]}', flush=True)


if __name__ == '__main__':
    main()
