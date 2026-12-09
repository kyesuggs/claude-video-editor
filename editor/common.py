"""Shared helpers for the editor kit: ffmpeg, probing, audio, voice activity, the face detector, project paths.
Everything runs on a normal laptop CPU with free tools. No accounts, no network after setup (except the first
download of the speech model by faster-whisper)."""
import json, os, re, shutil, subprocess, sys
os.environ.setdefault('OPENCV_LOG_LEVEL', 'ERROR')
import numpy as np

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
W, H, FPS = 1080, 1920, 30
SR = 48000
VIDEO_EXT = ('.mp4', '.mov', '.mkv', '.m4v', '.webm', '.avi')

# Safe zone for Reels / TikTok / Shorts on a 1080x1920 frame: app buttons and the caption block cover the rest.
SAFE_X0, SAFE_X1, SAFE_Y0, SAFE_Y1 = 60, 920, 384, 1248
BUTTONS_Y = 980    # the app buttons run down the right edge below this; above it a side card may reach the frame edge


def ffmpeg_exe():
    exe = os.environ.get('EDIT_FFMPEG') or shutil.which('ffmpeg')
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        sys.exit('No ffmpeg found. Run the setup again (it installs imageio-ffmpeg, which brings its own ffmpeg).')


FFMPEG = ffmpeg_exe()


def run(args, **kw):
    return subprocess.run([FFMPEG, '-nostdin', '-hide_banner'] + list(args), capture_output=True, **kw)


_filters = None


def has_filter(name):
    global _filters
    if _filters is None:
        _filters = run(['-filters']).stdout.decode('utf8', 'replace')
    return re.search(r'\s%s\s' % re.escape(name), _filters) is not None


def project_dir(name):
    """A project is a folder: <kit>/projects/<name>/ with raw/ (your clips), work/ (scratch) and out/ (renders).
    A full path works too."""
    p = name if os.path.isabs(name) or os.path.isdir(name) else os.path.join(KIT, 'projects', name)
    p = os.path.abspath(p)
    for d in ('raw', 'work', 'out'):
        os.makedirs(os.path.join(p, d), exist_ok=True)
    return p


def raw_clips(proj):
    d = os.path.join(proj, 'raw')
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.lower().endswith(VIDEO_EXT))


def work(proj, clip, ext):
    return os.path.join(proj, 'work', os.path.splitext(os.path.basename(clip))[0] + ext)


def probe(path):
    """dict(w, h, fps, dur, hdr, audio). w/h are the DISPLAY size (phone rotation applied), read from a decoded frame."""
    info = run(['-i', path]).stderr.decode('utf8', 'replace')
    m = re.search(r'Duration: (\d+):(\d+):([\d.]+)', info)
    if not m:
        raise RuntimeError(f'ffmpeg could not read {path}')
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    v = re.search(r'Stream #.*Video:.*', info)
    if not v:
        raise RuntimeError(f'{path} has no video stream')
    f = re.search(r'([\d.]+) fps', v.group(0))
    hdr = bool(re.search(r'arib-std-b67|smpte2084', v.group(0)))
    raw = run(['-i', path, '-frames:v', '1', '-f', 'image2pipe', '-vcodec', 'png', '-']).stdout
    from PIL import Image
    import io
    w, h = Image.open(io.BytesIO(raw)).size
    return dict(w=w, h=h, fps=float(f.group(1)) if f else 30.0, dur=dur, hdr=hdr,
                audio=bool(re.search(r'Stream #.*Audio:', info)))


def sdr_chain(info):
    """Filter text that turns an HDR phone clip (iPhone HLG / HDR10) into normal colours. Empty for normal clips.
    Without it HDR clips come out grey and washed."""
    if not info.get('hdr'):
        return ''
    if has_filter('zscale') and has_filter('tonemap'):
        return ('zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,'
                'zscale=t=bt709:m=bt709:r=tv,format=yuv420p,')
    print('WARNING: this clip is HDR and this ffmpeg has no zscale filter, so colours may look washed out. '
          'Fix: film with HDR video off, or install a full ffmpeg build.', file=sys.stderr)
    return ''


def read_frames(path, vf, w, h, ss=None, t=None, threads=2):
    """Yield RGB frames (h, w, 3) of `path` through the filter chain `vf` (which must end at w x h)."""
    a = ['-v', 'error', '-threads', str(threads)]
    if ss is not None:
        a += ['-ss', f'{ss:.4f}']
    a += ['-i', path]
    if t is not None:
        a += ['-t', f'{t:.4f}']
    a += ['-an', '-vf', vf, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']
    p = subprocess.Popen([FFMPEG, '-nostdin'] + a, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = w * h * 3
    try:
        while True:
            b = p.stdout.read(n)
            if len(b) < n:
                return
            yield np.frombuffer(b, np.uint8).reshape(h, w, 3)
    finally:
        p.stdout.close(); p.kill(); p.wait()


def read_audio(path, sr=16000, ss=None, t=None):
    a = ['-v', 'error']
    if ss is not None:
        a += ['-ss', f'{ss:.4f}']
    a += ['-i', path]
    if t is not None:
        a += ['-t', f'{t:.4f}']
    raw = run(a + ['-vn', '-ac', '1', '-ar', str(sr), '-f', 'f32le', '-']).stdout
    return np.frombuffer(raw, np.float32).copy()


# ---- voice activity by energy (10 ms frames). Energy, not the speech model: the model's word times drift at silences.
VOICE_DROP = 22.0   # dB under the file's loud speech (p90) that still counts as voice
FLOOR_UP = 10.0     # dB over the file's floor (p10) a voiced frame must also clear


def voiced_mask(a, sr=16000):
    """Boolean per 10 ms frame: is someone talking."""
    hop = sr // 100
    k = len(a) // hop
    if k < 5:
        return np.zeros(k, bool)
    env = 20 * np.log10(np.sqrt((a[:k * hop].reshape(k, hop) ** 2).mean(1) + 1e-12) + 1e-9)
    thr = max(float(np.percentile(env, 90)) - VOICE_DROP, float(np.percentile(env, 10)) + FLOOR_UP)
    return np.convolve((env > thr).astype(int), np.ones(3, int), 'same') >= 3


def silent_spans(mask):
    """[(t0, t1)] runs with no voice, in seconds."""
    out, s = [], None
    for i, v in enumerate(mask):
        if not v and s is None:
            s = i
        elif v and s is not None:
            out.append((s / 100, i / 100)); s = None
    if s is not None:
        out.append((s / 100, len(mask) / 100))
    return out


# ---- face detector: OpenCV YuNet (a 230 KB model shipped in editor/models, MIT). Falls back to OpenCV's built-in
# Haar faces if the model file is missing.
class Faces:
    def __init__(self):
        import cv2
        self.cv2 = cv2
        m = os.path.join(HERE, 'models', 'face_detection_yunet_2023mar.onnx')
        self.yn = None
        if os.path.exists(m) and hasattr(cv2, 'FaceDetectorYN'):
            self.yn = cv2.FaceDetectorYN.create(m, '', (320, 320), 0.6, 0.3, 50)
            self.name = 'opencv-yunet'
        else:
            self.haar = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, 'haarcascade_frontalface_default.xml'))
            self.name = 'opencv-haar'

    def detect(self, rgb):
        """[(x0, y0, x1, y1, score)] in pixels of the image given, biggest face first. Boxes are NOT clipped to the image,
        so a face that runs off the edge shows as a box outside the frame."""
        cv2 = self.cv2
        h, w = rgb.shape[:2]
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        out = []
        if self.yn is not None:
            self.yn.setInputSize((w, h))
            _, f = self.yn.detect(bgr)
            for r in (f if f is not None else []):
                out.append((float(r[0]), float(r[1]), float(r[0] + r[2]), float(r[1] + r[3]), float(r[14])))
        else:
            g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            for (x, y, fw, fh) in self.haar.detectMultiScale(g, 1.1, 5, minSize=(w // 12, w // 12)):
                out.append((float(x), float(y), float(x + fw), float(y + fh), 0.9))
        out.sort(key=lambda b: -(b[2] - b[0]) * (b[3] - b[1]))
        return out


def norm_word(w):
    return re.sub(r"[^a-z0-9']", '', w.lower().replace('’', "'"))


def load_json(p, default=None):
    if not os.path.exists(p):
        return default
    with open(p, encoding='utf8') as f:
        return json.load(f)


def save_json(p, obj):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf8') as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)


def font(size, bold=True):
    from PIL import ImageFont
    p = os.path.join(HERE, 'fonts', 'Inter-ExtraBold.ttf' if bold else 'Inter-SemiBold.ttf')
    try:
        return ImageFont.truetype(p, size)
    except Exception:
        return ImageFont.load_default(size)
