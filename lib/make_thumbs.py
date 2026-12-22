#!/usr/bin/env python3
"""make_thumbs.py CLIP_OR_FOLDER [--reel OUT.jpg --text "18 PTS|20 REB|7 BLK" --sub "FULL GAME HIGHLIGHTS" --at 10] [--tag "NBA 2K27"]
Makes 1280x720 gold-on-black custom thumbnails (JPEG, under 2 MB) from a real frame of each clip.
Folder mode: NAME.thumb.jpg beside every clip, label from the play type in the file name (reb/blk/pts/ast/turnover)."""
import sys, os, re, subprocess, tempfile, argparse
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "fonts", "Lato-Black.ttf")
GOLD = (255, 200, 40); W, H = 1280, 720
LABELS = {"reb": "REBOUND", "blk": "BLOCK", "pts": "BUCKET", "ast": "ASSIST", "turnover": "BLOOPER"}

def frame(src, t):
    out = tempfile.mktemp(suffix=".png")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(t), "-i", src, "-frames:v", "1", out], check=True)
    return out

def f(sz): return ImageFont.truetype(FONT, sz)

def stroke(d, xy, text, font, fill, sw=8):
    d.text(xy, text, font=font, fill=fill, stroke_width=sw, stroke_fill=(0, 0, 0))

def make(src, out, lines, sub, tag, at):
    im = Image.open(frame(src, at)).convert("RGB").resize((W, H))
    im = ImageEnhance.Contrast(ImageEnhance.Color(im).enhance(1.25)).enhance(1.12)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
    for x in range(W):                      # dark gradient on the left for the text
        a = int(215 * max(0, 1 - x / (W * 0.82)) ** 1.2)
        od.line([(x, 0), (x, H)], fill=(0, 0, 0, a))
    im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W - 1, H - 1], outline=GOLD, width=10)
    stroke(d, (48, 38), tag, f(58), (255, 255, 255), 6)
    n = len(lines); size = 190 if n == 1 else (150 if n == 2 else 128)
    y = 130 if n > 1 else 220
    for ln in lines:
        while d.textlength(ln, font=f(size)) > W * 0.62: size -= 6
        stroke(d, (48, y), ln, f(size), GOLD, 10); y += int(size * 1.0)
    if sub:
        s = 64
        while d.textlength(sub, font=f(s)) > W * 0.7: s -= 4
        d.rectangle([48, H - 150, 48 + d.textlength(sub, font=f(s)) + 40, H - 150 + s + 36], fill=GOLD)
        d.text((68, H - 150 + 14), sub, font=f(s), fill=(0, 0, 0))
    q = 92
    while True:
        im.save(out, "JPEG", quality=q)
        if os.path.getsize(out) < 1_900_000 or q < 60: break
        q -= 8

def label_for(name):
    m = re.search(r"_(\d+m\d+)_([a-z\-]+)\.", name)
    kinds = (m.group(2) if m else "").split("-")
    names = [LABELS[k] for k in kinds if k in LABELS]
    return (names[:2] or ["RAQUAN"]), (m.group(1).replace("m", ":") if m else "")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("inp"); ap.add_argument("--reel"); ap.add_argument("--text")
    ap.add_argument("--sub", default=""); ap.add_argument("--at", type=float, default=9); ap.add_argument("--tag", default="NBA 2K27  |  RAQUAN")
    a = ap.parse_args()
    if a.reel:
        make(a.inp, a.reel, a.text.split("|"), a.sub, a.tag, a.at); print("wrote", a.reel); sys.exit()
    files = [os.path.join(a.inp, x) for x in sorted(os.listdir(a.inp))] if os.path.isdir(a.inp) else [a.inp]
    for p in files:
        if not p.endswith(".mp4") or ".bleeped" in p: continue
        lines, t = label_for(os.path.basename(p))
        out = p[:-4] + ".thumb.jpg"
        if os.path.exists(out): continue
        make(p, out, lines, ("GAME 1  " + t) if t else "", a.tag, a.at); print("wrote", out)
