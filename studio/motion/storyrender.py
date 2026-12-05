"""Storyboard JSON -> finished MP4, fully local (Kokoro voice + PIL motion graphics + ffmpeg).

Production loop (audio first, so picture always matches the voice):
  1. voice every scene's narration with Kokoro and measure each clip's exact length
  2. scene length = voice length + a short breath (the requested duration_seconds is only used with --silent)
  3. draw each frame: background, the scene's visual (title/bullets/stat/chart/quote/compare/character),
     camera move, karaoke captions, progress bar, cut flash
  4. stream frames straight into ffmpeg with the stitched voice track -> 9:16, 16:9 or 1:1 MP4

Usage via motion.py:  python3 motion.py story --topic "..." [--duration 30] [--aspect 9:16]
                      python3 motion.py story --script my_storyboard.json [--silent]
"""
import json, math, os, random, re, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont

import storyboard as SB

FPS = 30
BREATH = 0.35          # silence after each line before the cut
LEAD = 0.08            # voice starts this long after the cut
FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts')
_fc = {}


def font(weight, size):
    k = (weight, int(size))
    if k not in _fc:
        _fc[k] = ImageFont.truetype(os.path.join(FONTS, f'Poppins-{weight}.ttf'), int(size))
    return _fc[k]


def cl(x, a=0.0, b=1.0): return max(a, min(b, x))
def seg(t, a, b): return cl((t - a) / (b - a)) if b > a else float(t >= a)
def eo(x): x = cl(x); return 1 - (1 - x) ** 3
def eback(x):
    x = cl(x); c = 1.70158
    return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2
def mix(a, b, k): return tuple(int(round(x + (y - x) * k)) for x, y in zip(a, b))


# ---------------------------------------------------------------- timing + audio
def word_times(text, start, dur):
    """Kokoro gives no word timestamps; spread words over the clip by spoken length (chars + a gap)."""
    words = text.split()
    if not words: return []
    w = [len(re.sub(r'\W', '', x)) + 1.5 for x in words]
    tot = sum(w); t = start; out = []
    for word, wi in zip(words, w):
        d = dur * wi / tot; out.append((word, t, t + d)); t += d
    return out


def plan(sb, vo_meta=None):
    """Per-scene (start, length, voice_length). With voice: length follows the measured audio."""
    t = 0.0; out = []
    for s in sb['scenes']:
        key = f"s{s['scene_number']:02d}"
        vd = (vo_meta or {}).get(key, {}).get('dur')
        length = max(1.5, LEAD + vd + BREATH) if vd else s['duration_seconds']
        speak = vd if vd else max(0.5, length - BREATH - LEAD)
        out.append({'start': t, 'len': length, 'speak': speak, 'key': key})
        t += length
    return out, t


def voice_scenes(sb, out_dir):
    import voice
    return voice.make([(f"s{s['scene_number']:02d}", s['narration']) for s in sb['scenes']], out_dir=out_dir)


def build_audio(timing, total, vo_dir, out_wav, music=None, music_gain=0.12):
    import soundfile as sf
    sr = 24000
    track = np.zeros(int((total + 0.5) * sr), np.float32)
    for tm in timing:
        p = os.path.join(vo_dir, f"vo_{tm['key']}.wav") if vo_dir else None
        if p and os.path.exists(p):
            a, r = sf.read(p, dtype='float32')
            if a.ndim > 1: a = a.mean(1)
            if r != sr:
                from scipy.signal import resample_poly
                a = resample_poly(a, sr, r).astype(np.float32)
            i = int((tm['start'] + LEAD) * sr); track[i:i + len(a)] += a[:len(track) - i]
    if music and os.path.exists(music):
        m, r = sf.read(music, dtype='float32')
        if m.ndim > 1: m = m.mean(1)
        if r != sr:
            from scipy.signal import resample_poly
            m = resample_poly(m, sr, r).astype(np.float32)
        m = np.resize(m, len(track)) * music_gain
        fade = min(len(m), sr); m[-fade:] *= np.linspace(1, 0, fade)
        track += m
    peak = float(np.abs(track).max() or 1)
    if peak > 0.98: track *= 0.98 / peak
    sf.write(out_wav, track, sr)
    return out_wav


# ---------------------------------------------------------------- drawing helpers
class Canvas:
    def __init__(self, W, H, pal):
        self.W, self.H, self.pal = W, H, pal
        self.u = min(W, H) / 1080.0            # layout unit: 1.0 at 1080 px short side
        self.vertical = H > W

    def wrap(self, text, f, max_w):
        words, lines, cur = text.split(), [], ''
        for w in words:
            nxt = (cur + ' ' + w).strip()
            if cur and f.getlength(nxt) > max_w: lines.append(cur); cur = w
            else: cur = nxt
        if cur: lines.append(cur)
        return lines

    def fit(self, text, weight, size, max_w, max_lines=3):
        while size > 20:
            f = font(weight, size); lines = self.wrap(text, f, max_w)
            if len(lines) <= max_lines and all(f.getlength(l) <= max_w for l in lines): return f, lines
            size *= 0.9
        f = font(weight, size); return f, self.wrap(text, f, max_w)


def background(cv, scene_idx):
    W, H, bg, acc = cv.W, cv.H, cv.pal['bg'], cv.pal['accent']
    top, bot = mix(bg, (255, 255, 255), 0.06), mix(bg, (0, 0, 0), 0.35)
    g = np.linspace(0, 1, H)[:, None, None]
    arr = (np.array(top)[None, None] * (1 - g) + np.array(bot)[None, None] * g).repeat(W, 1)
    yy, xx = np.mgrid[0:H, 0:W]
    rng = random.Random(scene_idx * 7919)
    cx, cy = rng.uniform(0.2, 0.8) * W, rng.uniform(0.15, 0.45) * H
    r = ((xx - cx) ** 2 + (yy - cy) ** 2) ** 0.5 / max(W, H)
    arr += np.array(acc)[None, None] * (np.clip(0.55 - r, 0, 1) ** 2 * 0.35)[..., None]
    v = ((xx / W - 0.5) ** 2 + (yy / H - 0.5) ** 2) ** 0.5
    arr *= (1 - np.clip(v - 0.35, 0, 1) * 0.9)[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), 'RGB')


def text_center(d, cv, lines, f, y, fill, k=1.0, gap=1.12, stagger=0.0, t=None, t0=0.0):
    """Draw centred lines; each line rises+fades in (k=global reveal 0..1, stagger per line in seconds)."""
    lh = f.size * gap
    for i, ln in enumerate(lines):
        kk = eo(seg(t, t0 + i * stagger, t0 + i * stagger + 0.35)) if t is not None else k
        if kk <= 0: continue
        w = f.getlength(ln); yy = y + i * lh + (1 - kk) * 40 * cv.u
        d.text(((cv.W - w) / 2, yy), ln, font=f, fill=fill + (int(255 * kk),),
               stroke_width=max(1, int(3 * cv.u)), stroke_fill=(0, 0, 0, int(140 * kk)))
    return y + len(lines) * lh


def headline(d, cv, text, t, y=None, size=92):
    if not text: return (y or cv.H * 0.14)
    f, lines = cv.fit(text.upper(), 'Black', size * cv.u, cv.W * 0.86, 3)
    y = cv.H * (0.13 if cv.vertical else 0.10) if y is None else y
    end = text_center(d, cv, lines, f, y, cv.pal['fg'], t=t, stagger=0.08)
    bw = cv.W * 0.18 * eo(seg(t, 0.15, 0.6))
    d.rounded_rectangle(((cv.W - bw) / 2, end + 14 * cv.u, (cv.W + bw) / 2, end + 24 * cv.u), radius=5 * cv.u,
                        fill=cv.pal['accent'] + (255,))
    return end + 60 * cv.u


# ---------------------------------------------------------------- visual types
def v_title(d, cv, v, t, sc):
    text = v['headline'] or sc['narration']
    f, lines = cv.fit(text.upper(), 'Black', 150 * cv.u, cv.W * 0.86, 4)
    lh = f.size * 1.08; y0 = cv.H * 0.42 - len(lines) * lh / 2
    words = [w for ln in lines for w in ln.split()]
    wi = 0
    for li, ln in enumerate(lines):
        x = (cv.W - f.getlength(ln)) / 2
        for w in ln.split():
            k = eback(seg(t, 0.05 + wi * 0.09, 0.4 + wi * 0.09)); a = cl(k)
            col = cv.pal['accent'] if wi == len(words) - 1 and len(words) > 1 else cv.pal['fg']
            d.text((x, y0 + li * lh + (1 - k) * 60 * cv.u), w, font=f, fill=col + (int(255 * a),),
                   stroke_width=int(4 * cv.u), stroke_fill=(0, 0, 0, int(160 * a)))
            x += f.getlength(w + ' '); wi += 1


def v_bullets(d, cv, v, t, sc):
    y = headline(d, cv, v['headline'], t) + 30 * cv.u
    f = font('Bold', (74 if cv.vertical else 56) * cv.u)
    x0 = cv.W * (0.12 if cv.vertical else 0.22); maxw = cv.W - x0 - cv.W * 0.08
    for i, it in enumerate(v['items']):
        k = eo(seg(t, 0.35 + i * 0.45, 0.75 + i * 0.45))
        if k <= 0: continue
        lines = cv.wrap(it, f, maxw); xo = (1 - k) * -80 * cv.u; a = int(255 * k)
        r = 16 * cv.u; cy = y + f.size * 0.62
        d.ellipse((x0 - 46 * cv.u + xo - r, cy - r, x0 - 46 * cv.u + xo + r, cy + r), fill=cv.pal['accent'] + (a,))
        for j, ln in enumerate(lines):
            d.text((x0 + xo, y + j * f.size * 1.1), ln, font=f, fill=cv.pal['fg'] + (a,),
                   stroke_width=int(2 * cv.u), stroke_fill=(0, 0, 0, a // 2))
        y += len(lines) * f.size * 1.1 + (56 if cv.vertical else 30) * cv.u


def v_stat(d, cv, v, t, sc):
    headline(d, cv, v['headline'], t)
    val = v['value'] or '—'
    m = re.match(r'^([^\d]*)([\d.,]+)(.*)$', val)
    if m:  # count up the number part
        num = float(m.group(2).replace(',', '')); dec = len(m.group(2).split('.')[1]) if '.' in m.group(2) else 0
        cur = num * eo(seg(t, 0.2, 1.3))
        s = f'{cur:,.{dec}f}' if ',' in m.group(2) else f'{cur:.{dec}f}'
        val = m.group(1) + s + m.group(3)
    f, _ = cv.fit(v['value'] or '—', 'Black', 330 * cv.u, cv.W * 0.86, 1)
    k = eback(seg(t, 0.1, 0.55)); w = f.getlength(val); y = cv.H * 0.38 - f.size / 2
    d.text(((cv.W - w) / 2, y + (1 - k) * 50 * cv.u), val, font=f, fill=cv.pal['accent'] + (int(255 * cl(k)),),
           stroke_width=int(5 * cv.u), stroke_fill=(0, 0, 0, 170))
    if v['label']:
        fl, lines = cv.fit(v['label'], 'SemiBold', 70 * cv.u, cv.W * 0.8, 2)
        text_center(d, cv, lines, fl, y + f.size * 1.15, cv.pal['fg'], t=t, t0=0.5)


def v_chart(d, cv, v, t, sc):
    y_top = headline(d, cv, v['headline'], t) + 40 * cv.u
    data = v['data']; n = len(data); hi = max(abs(x['value']) for x in data) or 1
    left, right = cv.W * 0.1, cv.W * 0.9
    base = cv.H * (0.70 if cv.vertical else 0.72); top = y_top + 60 * cv.u
    gap = (right - left) / n; bw = gap * 0.62
    fv, fl = font('Black', 54 * cv.u), font('SemiBold', 38 * cv.u)
    d.line((left, base, right, base), fill=cv.pal['fg'] + (120,), width=max(2, int(3 * cv.u)))
    big = max(range(n), key=lambda i: data[i]['value'])
    for i, x in enumerate(data):
        k = eo(seg(t, 0.3 + i * 0.18, 1.1 + i * 0.18))
        h = (base - top) * abs(x['value']) / hi * k; cx = left + gap * (i + 0.5)
        col = cv.pal['accent'] if i == big else mix(cv.pal['fg'], cv.pal['bg'], 0.45)
        if h > 1: d.rounded_rectangle((cx - bw / 2, base - h, cx + bw / 2, base), radius=10 * cv.u, fill=col + (255,))
        if k > 0.05:
            s = f"{x['value'] * k:g}" if k < 1 else f"{x['value']:g}"
            d.text((cx - fv.getlength(s) / 2, base - h - fv.size * 1.2), s, font=fv, fill=cv.pal['fg'] + (int(255 * k),))
        lab = cv.wrap(x['label'], fl, gap * 0.95)
        for j, ln in enumerate(lab[:2]):
            d.text((cx - fl.getlength(ln) / 2, base + 16 * cv.u + j * fl.size * 1.1), ln, font=fl, fill=cv.pal['fg'] + (220,))


def v_quote(d, cv, v, t, sc):
    text = v['headline'] or sc['narration']
    fq = font('Black', 320 * cv.u); k = eback(seg(t, 0, 0.4))
    d.text((cv.W * 0.08, cv.H * (0.16 if cv.vertical else 0.05) - (1 - k) * 40), '“', font=fq,
           fill=cv.pal['accent'] + (int(255 * cl(k)),))
    f, lines = cv.fit(text, 'Bold', 96 * cv.u, cv.W * 0.8, 5)
    words = text.split(); shown = int(len(words) * cl(seg(t, 0.2, 0.2 + 0.11 * len(words))) + 0.999)
    y = cv.H * 0.42 - len(lines) * f.size * 1.15 / 2; used = 0
    for i, ln in enumerate(lines):
        lw = ln.split(); part = ' '.join(lw[:max(0, shown - used)]); used += len(lw)
        if part:
            d.text((cv.W * 0.1, y + i * f.size * 1.15), part, font=f, fill=cv.pal['fg'] + (255,),
                   stroke_width=int(2 * cv.u), stroke_fill=(0, 0, 0, 120))
    if v['label']:
        fl = font('SemiBold', 50 * cv.u); kk = eo(seg(t, 0.8, 1.2))
        d.text((cv.W * 0.1, y + len(lines) * f.size * 1.15 + 30 * cv.u), '— ' + v['label'], font=fl,
               fill=cv.pal['accent'] + (int(255 * kk),))


def v_compare(d, cv, v, t, sc):
    y = headline(d, cv, v['headline'], t) + 20 * cv.u
    a, b = v['items'][:2]
    f = font('Bold', 62 * cv.u)
    if cv.vertical:
        boxes = [(cv.W * 0.08, y, cv.W * 0.92, y + cv.H * 0.2), (cv.W * 0.08, y + cv.H * 0.24, cv.W * 0.92, y + cv.H * 0.44)]
    else:
        boxes = [(cv.W * 0.08, y, cv.W * 0.48, cv.H * 0.78), (cv.W * 0.52, y, cv.W * 0.92, cv.H * 0.78)]
    for i, (txt, box) in enumerate(zip((a, b), boxes)):
        k = eback(seg(t, 0.3 + i * 0.5, 0.7 + i * 0.5)); al = cl(k)
        if al <= 0: continue
        good = i == 1; col = cv.pal['accent'] if good else mix(cv.pal['fg'], cv.pal['bg'], 0.55)
        x0, y0, x1, y1 = box; dy = (1 - k) * 60 * cv.u
        d.rounded_rectangle((x0, y0 + dy, x1, y1 + dy), radius=28 * cv.u, fill=mix(cv.pal['bg'], (0, 0, 0), 0.3) + (int(220 * al),),
                            outline=col + (int(255 * al),), width=max(3, int(6 * cv.u)))
        mx, my, m = x0 + 90 * cv.u, (y0 + y1) / 2 + dy, 34 * cv.u; lw = max(4, int(12 * cv.u)); c = col + (int(255 * al),)
        if good:
            d.line((mx - m, my, mx - m * 0.25, my + m * 0.75, mx + m, my - m * 0.8), fill=c, width=lw, joint='curve')
        else:
            d.line((mx - m, my - m, mx + m, my + m), fill=c, width=lw); d.line((mx - m, my + m, mx + m, my - m), fill=c, width=lw)
        lines = cv.wrap(txt, f, (x1 - x0) - 220 * cv.u)
        ty = (y0 + y1) / 2 + dy - len(lines) * f.size * 1.1 / 2
        for j, ln in enumerate(lines):
            d.text((x0 + 180 * cv.u, ty + j * f.size * 1.1), ln, font=f, fill=cv.pal['fg'] + (int(255 * al),))


_char_cache = {}
def character_art():
    if 'img' not in _char_cache:
        try:
            import config
            p = os.path.join(config.ASSETS, 'front.png')
            _char_cache['img'] = Image.open(p).convert('RGBA') if os.path.exists(p) else None
        except Exception:
            _char_cache['img'] = None
    return _char_cache['img']


def v_character(d, cv, v, t, sc, layer):
    art = character_art()
    k = eback(seg(t, 0, 0.5))
    if art is not None:
        h = int(cv.H * (0.55 if cv.vertical else 0.75) * (0.9 + 0.1 * cl(k)))
        w = int(art.width * h / art.height); im = art.resize((w, h), Image.LANCZOS)
        bob = math.sin(t * 2.2) * 8 * cv.u
        layer.alpha_composite(im, (int((cv.W - w) / 2), int(cv.H * (0.25 if cv.vertical else 0.12) + bob)))
    else:  # no character assets yet: brand badge so the scene still reads
        cs = sc.get('_sheet') or {}; name = (cs.get('name') or 'K')[:1].upper()
        r = min(cv.W, cv.H) * 0.2 * cl(k); cx, cy = cv.W / 2, cv.H * 0.4
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=cv.pal['accent'] + (255,))
        f = font('Black', max(10, r * 1.2)); d.text((cx - f.getlength(name) / 2, cy - f.size * 0.62), name, font=f, fill=cv.pal['bg'] + (255,))
    if v['headline']:
        headline(d, cv, v['headline'], t, y=cv.H * (0.08 if cv.vertical else 0.06), size=80)


VISUALS = {'title': v_title, 'bullets': v_bullets, 'stat': v_stat, 'chart': v_chart, 'quote': v_quote,
           'compare': v_compare}


# ---------------------------------------------------------------- camera, captions, frame
def camera(mode, p, t, u):
    """-> (scale, dx, dy) applied to the content layer around the canvas centre."""
    e = p * p * (3 - 2 * p)
    if mode == 'slow_zoom_in': return 1.0 + 0.08 * e, 0, 0
    if mode == 'slow_zoom_out': return 1.08 - 0.08 * e, 0, 0
    if mode == 'push_in_fast': return 1.0 + 0.16 * eo(p * 2.5), 0, 0
    if mode == 'pan_left': return 1.06, (0.5 - e) * 70 * u, 0
    if mode == 'pan_right': return 1.06, (e - 0.5) * 70 * u, 0
    if mode == 'pan_up': return 1.06, 0, (0.5 - e) * 70 * u
    if mode == 'shake':
        a = 10 * u * max(0.0, 1 - p * 1.5)
        return 1.03, math.sin(t * 61) * a, math.cos(t * 47) * a
    return 1.0, 0, 0


def apply_camera(layer, scale, dx, dy):
    if scale == 1.0 and not dx and not dy: return layer
    W, H = layer.size; cx, cy = W / 2, H / 2
    inv = 1 / scale
    return layer.transform((W, H), Image.AFFINE, (inv, 0, cx - inv * (cx + dx), 0, inv, cy - inv * (cy + dy)),
                           resample=Image.BILINEAR)


def captions(img, cv, words, now):
    """3-word karaoke chunks; the word being spoken is accent-coloured and slightly larger."""
    if not words: return
    chunks = [words[i:i + 3] for i in range(0, len(words), 3)]
    cur = next((c for c in chunks if c[0][1] <= now < c[-1][2] + 0.05), None)
    if cur is None: return
    d = ImageDraw.Draw(img)
    txt = [w.upper() for w, _, _ in cur]; size = (84 if cv.vertical else 66) * cv.u
    while True:
        f = font('ExtraBold', size); sp = f.getlength(' ')
        total = sum(f.getlength(w) for w in txt) + sp * (len(txt) - 1)
        if total <= cv.W * 0.9 or size < 30: break
        size *= 0.92
    x = (cv.W - total) / 2; y = cv.H * (0.80 if cv.vertical else 0.87)
    for (w, a, b), s in zip(cur, txt):
        on = a <= now < b
        d.text((x, y - (6 * cv.u if on else 0)), s, font=f, fill=cv.pal['accent'] if on else (255, 255, 255),
               stroke_width=max(3, int(7 * cv.u)), stroke_fill=(0, 0, 0))
        x += f.getlength(s) + sp


class Renderer:
    def __init__(self, sb, timing, total):
        self.sb, self.timing, self.total = sb, timing, total
        W, H = SB.ASPECTS[sb['aspect']]
        self.cv = Canvas(W, H, sb['palette'])
        self.bgs = {}
        self.words = [word_times(s['narration'], tm['start'] + LEAD, tm['speak']) for s, tm in zip(sb['scenes'], timing)]

    def scene_at(self, now):
        for i, tm in enumerate(self.timing):
            if now < tm['start'] + tm['len']: return i
        return len(self.timing) - 1

    def frame(self, now):
        cv = self.cv; i = self.scene_at(now); sc = dict(self.sb['scenes'][i]); tm = self.timing[i]
        sc['_sheet'] = self.sb.get('character_sheet')
        t = now - tm['start']; p = cl(t / tm['len'])
        if i not in self.bgs: self.bgs = {i: background(cv, i)}
        img = self.bgs[i].copy()
        layer = Image.new('RGBA', (cv.W, cv.H), (0, 0, 0, 0)); d = ImageDraw.Draw(layer)
        v = sc['visual']
        if v['type'] == 'character': v_character(d, cv, v, t, sc, layer)
        else: VISUALS[v['type']](d, cv, v, t, sc)
        s, dx, dy = camera(sc['camera_motion'], p, t, cv.u)
        pop = 1 + 0.05 * (1 - eo(seg(t, 0, 0.25)))          # cut punch-in
        layer = apply_camera(layer, s * pop, dx, dy)
        img.paste(layer, (0, 0), layer)
        captions(img, cv, self.words[i], now)
        d2 = ImageDraw.Draw(img)                              # progress bar
        d2.rectangle((0, 0, cv.W * cl(now / self.total), max(4, int(8 * cv.u))), fill=cv.pal['accent'])
        flash = 1 - seg(t, 0, 0.12) if i > 0 else 0
        if flash > 0: img = Image.blend(img, Image.new('RGB', img.size, (255, 255, 255)), 0.35 * flash)
        fade = max(seg(now, self.total - 0.4, self.total), 1 - seg(now, 0, 0.2))
        if fade > 0: img = Image.blend(img, Image.new('RGB', img.size, (0, 0, 0)), fade)
        return img


def render(sb, out_mp4, work_dir, use_voice=True, music=None, log=print):
    """Full loop. Returns {'video', 'storyboard', 'duration', 'warnings'}."""
    sb, warn = SB.validate(sb)
    os.makedirs(work_dir, exist_ok=True)
    vo_dir = os.path.join(work_dir, 'voice'); meta = None
    if use_voice:
        meta = voice_scenes(sb, vo_dir); log(f'voiced {len(meta)} scenes')
    timing, total = plan(sb, meta)
    for s, tm in zip(sb['scenes'], timing): s['duration_seconds'] = round(tm['len'], 3)
    json.dump(sb, open(os.path.join(work_dir, 'storyboard.json'), 'w'), indent=1, ensure_ascii=False)
    open(os.path.join(work_dir, 'storyboard.md'), 'w').write(SB.to_markdown(sb))
    wav = build_audio(timing, total, vo_dir if use_voice else None, os.path.join(work_dir, 'track.wav'), music)
    R = Renderer(sb, timing, total); W, H = R.cv.W, R.cv.H
    tmp = out_mp4 + '.tmp.mp4'
    ff = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
                           '-r', str(FPS), '-i', '-', '-i', wav, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264',
                           '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k',
                           '-shortest', '-movflags', '+faststart', tmp], stdin=subprocess.PIPE)
    n = int(math.ceil(total * FPS))
    try:
        for fi in range(n):
            ff.stdin.write(R.frame(fi / FPS).tobytes())
    finally:
        ff.stdin.close()
    if ff.wait(): raise RuntimeError('ffmpeg failed')
    os.replace(tmp, out_mp4)
    return {'video': out_mp4, 'storyboard': os.path.join(work_dir, 'storyboard.json'), 'duration': round(total, 2), 'warnings': warn}


def contact_sheet(sb, out_jpg, cols=4):
    """One frame from the middle of every scene, for a quick look without rendering video."""
    sb, _ = SB.validate(sb); timing, total = plan(sb)
    R = Renderer(sb, timing, total)
    thumbs = [R.frame(tm['start'] + tm['len'] * 0.7) for tm in timing]
    tw = 360; th = int(tw * R.cv.H / R.cv.W); rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * tw, rows * th), (0, 0, 0))
    for i, im in enumerate(thumbs):
        sheet.paste(im.resize((tw, th), Image.LANCZOS), ((i % cols) * tw, (i // cols) * th))
    sheet.save(out_jpg, quality=88)
    return out_jpg
