#!/usr/bin/env python3
"""GtaxZombies clip studio: export every clip in 3 formats.

  9:16  1080x1920  Shorts, TikTok, Reels         (talker-framed crop)
  1:1   1080x1080  Instagram, Facebook, LinkedIn  (talker-framed crop)
  16:9  1920x1080  YouTube, X                     (full frame; blurred fill if the source isn't 16:9)

Usage:
  python3 export_formats.py SOURCE.mp4 clips.json [--out exports] [--formats 9x16,1x1,16x9]
                            [--watermark assets/gtax_zombies_watermark.png]

Output is always logo-free (<name>_<fmt>.mp4): TikTok API posts must carry no
watermark, logo, link or promo text. --watermark also writes
<name>_<fmt>.branded.mp4 with the logo top right, for Metricool and manual posts.

clips.json is a list of the moments your pipeline already picked:
  [{"name": "clip1", "start": 12.5, "end": 41.0, "srt": "captions/clip1.srt"}]
"srt" is optional, with timings relative to the clip start. When present, captions
are burned into every format, sized for that format.

Framing (9:16 and 1:1): the camera follows the TALKER, not whoever was seen first.
  - Each face gets a track id; the talker is the face whose mouth moved most over
    the last ~0.75 s. Listeners mostly stay still.
  - A speaker change is a hard cut to that speaker's angle (no sliding across the frame).
  - Within a shot the camera holds still. It pans only when the talker has moved
    past a dead zone, and the pan takes about 0.6 s.
  - A switch needs a clear lead and at least 1.25 s on the current speaker, so the
    angle does not flicker between two people who talk over each other.

Needs ffmpeg built with libass (Homebrew's ffmpeg has it) and: pip install opencv-python
Face detection: YuNet model in assets/ on OpenCV 5.x, Haar cascade on 4.x.
"""
import os
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")  # hide harmless DNN backend warnings
import argparse, json, pathlib, shutil, subprocess, sys, tempfile

import cv2
import numpy as np

FORMATS = {
    "9x16": dict(w=1080, h=1920, ar=9 / 16, font=16, margin=70),
    "1x1": dict(w=1080, h=1080, ar=1.0, font=15, margin=24),
    "16x9": dict(w=1920, h=1080, ar=16 / 9, font=15, margin=20),
}
STEP = 0.25       # seconds between samples (mouth movement needs finer steps than face position)
DEAD = 0.04       # fraction of the crop size the talker may drift before the camera pans
SETTLE = 0.5     # the talker must stay past the dead zone this long before a pan starts (ignores jitter)
PUNCH_IN = 1.25   # vertical sources have no room to pan, so the crop is a 1.25x punch-in on the talker
PAN_SEC = 0.6     # a pan to a moved talker takes this long
MIN_SHOT = 1.25   # seconds a speaker keeps the angle before a switch is allowed
MAX_TRACKS = 6    # more faces than this in one window is a false-positive storm; extras are ignored
CUT_EPS = 0.001   # a hard cut is a ramp this long (one frame at most)
HERE = pathlib.Path(__file__).resolve().parent
MODEL = "haarcascade_frontalface_default.xml"
YUNET = "face_detection_yunet_2023mar.onnx"


def _find(name):
    for p in (HERE / "assets" / name, HERE / name):
        if p.exists():
            return p
    return None


def make_detector(w, h):
    """Return detect(bgr_img) -> [(x, y, w, h), ...].

    OpenCV 5.x removed CascadeClassifier from opencv-python, so prefer the YuNet
    DNN detector (assets/face_detection_yunet_2023mar.onnx, also more accurate)
    and fall back to the Haar cascade on OpenCV 4.x.
    """
    yunet = _find(YUNET)
    if yunet and hasattr(cv2, "FaceDetectorYN"):
        det = cv2.FaceDetectorYN.create(str(yunet), "", (w, h), 0.6, 0.3, 5000)

        def detect(img):
            _, faces = det.detect(img)
            return [] if faces is None else [tuple(float(v) for v in f[:4]) for f in faces]
        return detect
    haar = _find(MODEL)
    if haar is None and hasattr(cv2, "data"):
        p = pathlib.Path(cv2.data.haarcascades) / MODEL
        haar = p if p.exists() else None
    if haar and hasattr(cv2, "CascadeClassifier"):
        cascade = cv2.CascadeClassifier(str(haar))

        def detect(img):
            g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            return [tuple(map(float, f)) for f in cascade.detectMultiScale(g, 1.1, 5, minSize=(30, 30))]
        return detect
    sys.exit(f"No face detector available. Put {YUNET} in {HERE / 'assets'}.")


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height", "-of", "json", str(path)],
                       capture_output=True, text=True, check=True)
    s = json.loads(r.stdout)["streams"][0]
    return s["width"], s["height"]


def frame_rate(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=avg_frame_rate", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True).stdout.strip()
    n, _, d = r.partition("/")
    return float(n) / float(d or 1) if float(d or 1) else 30.0


def has_audio(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                        "stream=index", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return bool(r.stdout.strip())


def analyze(src, start, end):
    """Stream frames from ffmpeg and return one row per sample:
    {"t": seconds from clip start, "faces": [(cx, cy, face_w, mouth), ...]}.
    cx, cy and face_w are in source pixels. mouth is the mean grey-level change in the
    lower face since the previous sample: talkers move their mouths, listeners mostly do not.
    Frames are read one at a time, so a 5-minute window does not fill memory.

    Frames come from ffmpeg (frame-accurate seek, every k-th frame), not cv2 seeking:
    OpenCV's CAP_PROP_POS_MSEC lands on the wrong frame in H.264 files.
    """
    W, H = probe(src)
    sw = 640
    sh = int(round(H * sw / W / 2)) * 2
    scale = sw / W
    fps = frame_rate(src)
    k = max(1, round(fps * STEP))  # every k-th decoded frame = one sample, at an exact time
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start}", "-to", f"{end}", "-i", str(src),
           "-vf", f"select='not(mod(n\\,{k}))',scale={sw}:{sh},format=bgr24",
           "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    fsz = sw * sh * 3
    detect = make_detector(sw, sh)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    rows, prev = [], None
    try:
        while True:
            buf = proc.stdout.read(fsz)
            if len(buf) < fsz:
                break
            img = np.frombuffer(buf, np.uint8).reshape(sh, sw, 3)
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            faces = []
            for x, y, w, h in detect(np.ascontiguousarray(img)):
                mouth = 0.0
                if prev is not None:
                    ya, yb = max(int(y + 0.62 * h), 0), min(int(y + 0.92 * h), sh)
                    xa, xb = max(int(x + 0.25 * w), 0), min(int(x + 0.75 * w), sw)
                    if yb > ya and xb > xa:
                        a = gray[ya:yb, xa:xb].astype(np.int16)
                        b = prev[ya:yb, xa:xb].astype(np.int16)
                        mouth = float(np.abs(a - b).mean())
                faces.append(((x + w / 2) / scale, (y + h / 2) / scale, w / scale, mouth))
            rows.append({"t": len(rows) * k / fps, "faces": faces})
            prev = gray
    finally:
        proc.stdout.close()
        proc.wait()
    return rows


def assign_tracks(rows, W):
    """Give each face a persistent track id. A detection joins the track whose last centre
    is nearest horizontally (within 25% of the width); otherwise it starts a new track.
    Rows are rewritten to hold (tid, cx, cy, face_w, mouth)."""
    last = {}  # tid -> (cx, cy) at the last sample it was seen
    for row in rows:
        taken, out = set(), []
        for cx, cy, fw, mouth in row["faces"]:
            best, bd = None, None
            for tid, (lx, ly) in last.items():
                if tid in taken or abs(cx - lx) >= 0.25 * W:
                    continue
                d = abs(cx - lx) + abs(cy - ly)
                if bd is None or d < bd:
                    best, bd = tid, d
            if best is None:
                if len(last) >= MAX_TRACKS:
                    continue
                best = max(last, default=-1) + 1
            taken.add(best)
            last[best] = (cx, cy)
            out.append((best, cx, cy, fw, mouth))
        row["faces"] = out
    return rows


def talker_plan(rows, W, H):
    """Decide, sample by sample, whose angle the frame shows.
    Returns [(t, tid, cx, cy), ...]. tid is None until a face has been seen; cx, cy
    fall back to the frame centre then. The talker is the face with the most mouth
    movement averaged over about 0.75 s either side. A switch needs a clear lead
    (1.5x and +0.5 grey levels) and MIN_SHOT since the last switch, or the current
    speaker has left the frame."""
    n = len(rows)
    if n == 0:
        return []
    half = max(1, round(0.75 / STEP))
    min_shot_n = max(1, round(MIN_SHOT / STEP))
    per = [{tid: (cx, cy, m) for tid, cx, cy, _fw, m in row["faces"]} for row in rows]

    def smoothed(i):
        acc = {}
        for j in range(max(0, i - half), min(n, i + half + 1)):
            for tid, (_cx, _cy, m) in per[j].items():
                acc.setdefault(tid, []).append(m)
        return {tid: sum(v) / len(v) for tid, v in acc.items()}

    plan, cur, last_switch = [], None, -10 ** 9
    lastpos = {}
    for i, row in enumerate(rows):
        for tid, (cx, cy, _m) in per[i].items():
            lastpos[tid] = (cx, cy)
        if per[i]:
            sc = smoothed(i)
            best = max(per[i], key=lambda t: sc.get(t, 0.0))
            if cur not in per[i]:
                cur, last_switch = best, i
            elif best != cur and sc.get(best, 0.0) >= 1.5 * sc.get(cur, 0.0) + 0.5 and i - last_switch >= min_shot_n:
                cur, last_switch = best, i
        cx, cy = lastpos.get(cur, (W / 2, H / 2)) if cur is not None else (W / 2, H / 2)
        plan.append((row["t"], cur, cx, cy))
    return plan


def crop_size(W, H, ar, zoom=1.0):
    """Crop box (w, h) with aspect `ar`, from the largest box the source allows, then zoomed in by `zoom`."""
    if W / H > ar:  # source wider than target: full height
        cw, ch = int(H * ar) // 2 * 2, H
    else:           # source taller than target: full width
        cw, ch = W, int(W / ar) // 2 * 2
    return max(2, int(cw / zoom) // 2 * 2), max(2, int(ch / zoom) // 2 * 2)


def camera_keys(plan, W, H, ar, zoom=1.0):
    """Crop-centre keyframes on both axes, as {"x": [(t, centre)], "y": [(t, centre)]} and the crop size.
    A speaker change is a hard cut to that speaker's angle. Within a shot the camera holds still and
    pans (PAN_SEC) only when the talker is beyond DEAD of the crop size from the held centre on either axis.
    Returns (crop_w, crop_h, keys)."""
    cw, ch = crop_size(W, H, ar, zoom)
    size = {"x": cw, "y": ch}
    span = {"x": W, "y": H}

    def target(p):
        out = []
        for axis, v in (("x", p[2]), ("y", p[3])):
            half = size[axis] / 2
            out.append(min(max(v, half), span[axis] - half))
        return tuple(out)

    if not plan:
        return cw, ch, {"x": [(0.0, W / 2)], "y": [(0.0, H / 2)]}
    hold = target(plan[0])
    keys = {"x": [(plan[0][0], hold[0])], "y": [(plan[0][0], hold[1])]}

    def add(t, vx, vy):
        for axis, v in (("x", vx), ("y", vy)):
            keys[axis].append((max(t, keys[axis][-1][0] + 1e-3), v))

    def now(t):
        return tuple(float(np.interp(t, [k[0] for k in keys[a]], [k[1] for k in keys[a]])) for a in ("x", "y"))

    dead = {"x": DEAD * cw, "y": DEAD * ch}
    shot, busy_until, off_since = plan[0][1], -1.0, None
    for p in plan[1:]:
        t, tid = p[0], p[1]
        tgt = target(p)
        if tid != shot:  # speaker change: hard cut to the new speaker's angle
            c = now(t - CUT_EPS)
            add(t - CUT_EPS, *c)
            add(t, *tgt)
            hold, shot, busy_until, off_since = tgt, tid, t, None
            continue
        off = abs(tgt[0] - hold[0]) > dead["x"] or abs(tgt[1] - hold[1]) > dead["y"]
        if not off or t < busy_until:
            off_since = None
            continue
        if off_since is None:
            off_since = t
        if t - off_since >= SETTLE:  # talker has stayed off-centre long enough: pan
            add(t, *now(t))
            add(t + PAN_SEC, *tgt)
            hold, busy_until, off_since = tgt, t + PAN_SEC, None
    add(plan[-1][0] + STEP, *hold)
    return cw, ch, keys


def crop_filter(W, H, ar, plan, fps, zoom=1.0, cmd_name="gzcrop.cmd"):
    """Crop box with aspect `ar`, following the talker's angle (see camera_keys).
    Returns (filter, sendcmd_text). The crop offsets are fed frame by frame through ffmpeg's
    sendcmd from a small file, linearly interpolated between keyframes.
    (A single nested if() expression broke ffmpeg on long windows: 300 s = 600 keys.)
    """
    cw, ch, keys = camera_keys(plan, W, H, ar, zoom)
    size = {"x": cw, "y": ch}
    span = {"x": W, "y": H}
    end_t = max(k[0] for a in keys for k in keys[a])
    frame_t = np.arange(0.0, end_t + 1.0 / fps, 1.0 / fps)
    offs = {}
    for axis in ("x", "y"):
        ts = np.array([k[0] for k in keys[axis]], float)
        vals = np.array([k[1] - size[axis] / 2 for k in keys[axis]], float)
        vals = np.clip(vals, 0, span[axis] - size[axis])
        pos = np.interp(frame_t, ts, vals) if len(ts) > 1 else np.full(len(frame_t), vals[0])
        offs[axis] = np.floor(pos / 2) * 2  # even offsets keep yuv420p chroma aligned
    lines = []
    for i, t in enumerate(frame_t):
        lines.append(f"{t:.4f} crop@gz x {offs['x'][i]:.0f};")
        lines.append(f"{t:.4f} crop@gz y {offs['y'][i]:.0f};")
    cmds = "\n".join(lines)
    x0, y0 = int(offs["x"][0]), int(offs["y"][0])
    return f"sendcmd=f={cmd_name},crop@gz={cw}:{ch}:{x0}:{y0}", cmds


def talker_crop(src, start, end, ar, cmd_path):
    """Crop filter for one window (9:16 or 1:1), following the talker. Writes the per-frame
    commands to cmd_path (absolute) and returns the filter string, or None when no face was
    found, so the caller keeps its static crop. Vertical sources get a PUNCH_IN zoom."""
    W, H = probe(src)
    plan = talker_plan(assign_tracks(analyze(src, start, end), W), W, H)
    if not any(p[1] is not None for p in plan):
        return None
    zoom = PUNCH_IN if W / H <= ar * 1.01 else 1.0
    text, cmds = crop_filter(W, H, ar, plan, frame_rate(src), zoom, cmd_name=cmd_path)
    pathlib.Path(cmd_path).write_text(cmds + "\n")
    return text


def caption_filter(fmt):
    f = FORMATS[fmt]
    style = (f"Fontname=Arial,Bold=1,Fontsize={f['font']},PrimaryColour=&H00FFFFFF,"
             f"OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=0,Alignment=2,MarginV={f['margin']}")
    return f",subtitles=c.srt:force_style='{style}'"


def export(src, clip, fmt, outdir, work, W, H, audio):
    f = FORMATS[fmt]
    start, end = float(clip["start"]), float(clip["end"])
    caps = caption_filter(fmt) if clip.get("srt") else ""
    src_ar = W / H
    if fmt == "16x9" and abs(src_ar - f["ar"]) < 0.02:
        vf = f"[0:v]scale={f['w']}:{f['h']}{caps}[v]"
    elif fmt == "16x9":
        vf = (f"[0:v]split[a][b];[a]scale={f['w']}:{f['h']}:force_original_aspect_ratio=increase,"
              f"crop={f['w']}:{f['h']},boxblur=30:2[bg];"
              f"[b]scale={f['w']}:{f['h']}:force_original_aspect_ratio=decrease[fg];"
              f"[bg][fg]overlay=(W-w)/2:(H-h)/2{caps}[v]")
    else:
        cmd_file = str((pathlib.Path(work) / "gzcrop.cmd").resolve())
        crop = talker_crop(src, start, end, f["ar"], cmd_file)
        if crop is None:  # no face in this clip: plain centre crop
            cw, ch = crop_size(W, H, f["ar"])
            crop = f"crop={cw}:{ch}:{(W - cw) // 2}:{(H - ch) // 2}"
        vf = f"[0:v]{crop},scale={f['w']}:{f['h']}{caps}[v]"
    out = pathlib.Path(outdir) / f"{clip['name']}_{fmt}.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start}", "-to", f"{end}", "-i", str(src),
           "-filter_complex", vf, "-map", "[v]"]
    if audio:
        cmd += ["-map", "0:a:0", "-c:a", "aac", "-b:a", "160k"]
    cmd += ["-c:v", "libx264", "-crf", "19", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(out.resolve())]
    subprocess.run(cmd, check=True, cwd=work)
    return out


def brand(clean, logo):
    """Logo top right, 4% inset, sized to 14% of the frame width (so 9:16, 1:1 and
    16:9 all read the same). Writes <clip>_<fmt>.branded.mp4 next to the clean file."""
    clean = pathlib.Path(clean)
    out = clean.with_name(clean.stem + ".branded.mp4")
    vf = ("[1:v][0:v]scale2ref=w=iw*0.14:h=ow/mdar[lg][base];"
          "[base][lg]overlay=W-w-W*0.04:H*0.04[v]")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(clean), "-i", str(logo),
           "-filter_complex", vf, "-map", "[v]", "-map", "0:a?", "-c:a", "copy",
           "-c:v", "libx264", "-crf", "19", "-preset", "medium", "-pix_fmt", "yuv420p",
           "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source")
    ap.add_argument("clips")
    ap.add_argument("--out", default="exports")
    ap.add_argument("--formats", default="9x16,1x1,16x9")
    ap.add_argument("--watermark", metavar="PNG",
                    help="also write a .branded.mp4 copy with this logo (clean copy is always kept)")
    a = ap.parse_args()
    logo = pathlib.Path(a.watermark).resolve() if a.watermark else None
    if logo and not logo.is_file():
        sys.exit(f"Missing watermark image: {logo}")
    fmts = [x.strip() for x in a.formats.split(",")]
    bad = [x for x in fmts if x not in FORMATS]
    if bad:
        sys.exit(f"Unknown format(s): {bad}. Use 9x16, 1x1, 16x9.")
    src = pathlib.Path(a.source).resolve()
    clips_path = pathlib.Path(a.clips).resolve()
    clips = json.loads(clips_path.read_text())
    W, H = probe(src)
    audio = has_audio(src)
    pathlib.Path(a.out).mkdir(parents=True, exist_ok=True)
    for clip in clips:
        with tempfile.TemporaryDirectory() as work:
            if clip.get("srt"):
                srt = (clips_path.parent / clip["srt"]).resolve()
                if not srt.exists():
                    sys.exit(f"Missing captions file: {srt}")
                shutil.copy(srt, pathlib.Path(work) / "c.srt")
            for fmt in fmts:
                out = export(src, clip, fmt, a.out, work, W, H, audio)
                print("exported:", out)
                if logo:
                    print("branded:", brand(out, logo))


if __name__ == "__main__":
    main()
