#!/usr/bin/env python3
"""scan_sheets.py VIDEO OUTDIR [STEP_SEC=60]: one frame every STEP seconds -> OUTDIR/sheet_01.jpg ... (30 frames per sheet, 5 x 6, each labeled with its time h:mm:ss).
A 15-second limit per frame, so a damaged spot is skipped instead of hanging. Needs ffmpeg/ffprobe and Pillow."""
import glob, os, subprocess, sys
from PIL import Image, ImageDraw
W, H = 384, 216
def dur(v):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", v], capture_output=True, text=True)
    return float(r.stdout.strip() or 0)
def hms(t): t = int(t); return "%d:%02d:%02d" % (t // 3600, t % 3600 // 60, t % 60)
def main(v, out, step):
    os.makedirs(os.path.join(out, "f"), exist_ok=True); total = dur(v); ts = list(range(step // 2, int(total), step)); got = []
    for t in ts:
        p = os.path.join(out, "f", "%06d.jpg" % t)
        if not (os.path.exists(p) and os.path.getsize(p)):
            try: subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", str(t), "-i", v, "-frames:v", "1", "-vf", "scale=%d:-2" % W, p], timeout=15)
            except Exception: pass
        if os.path.exists(p) and os.path.getsize(p): got.append((t, p))
    for f in glob.glob(os.path.join(out, "sheet_*.jpg")): os.unlink(f)
    for k in range(0, len(got), 30):
        sh = Image.new("RGB", (W * 5, H * 6), "black"); d = ImageDraw.Draw(sh)
        for j, (t, p) in enumerate(got[k:k + 30]):
            x, y = (j % 5) * W, (j // 5) * H
            sh.paste(Image.open(p).resize((W, H)), (x, y)); d.rectangle([x, y, x + 62, y + 14], fill="black"); d.text((x + 2, y + 1), hms(t), fill="yellow")
        sh.save(os.path.join(out, "sheet_%02d.jpg" % (k // 30 + 1)), quality=70)
    print("scan sheets: %d frames (every %ds, %s long) -> %d sheets in %s" % (len(got), step, hms(total), (len(got) + 29) // 30, out))
if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) < 2: raise SystemExit(__doc__)
    main(a[0], a[1], int(a[2]) if len(a) > 2 else 60)
