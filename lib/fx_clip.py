#!/usr/bin/env python3
"""fx_clip.py IN.mp4 OUT.mp4 "recipe" [--sfx DIR] [--marks 3.2,10.5 --preset hype|clutch|glitch]
Adds TakeKash effects to a clip. Recipe = comma-separated moments, times in seconds of the clip:
  punch@3.2[:0.5]        zoom punch that eases back          shake@3.2[:0.5]   camera shake
  flash@3.2              white flash hit                     rgb@3.2[:0.3]     color-split glitch pulse
  display@1.0:3.0=KILLS 7   digital LED display on screen from 1.0 s for 3.0 s
  <sound>@3.2[:0.8]      sound effect (airhorn bassdrop boom impact whoosh riser scratch ding glitch coin stinger), optional volume
Presets stack on each mark: hype = punch+flash+rgb+impact | clutch = riser before, then bassdrop+punch+shake | glitch = rgb+glitch+shake.
Example: fx_clip.py clip.mp4 out.mp4 "display@0.5:2.5=7 BLOCKS,punch@6.1,impact@6.1,flash@6.1"
Needs ffmpeg, Pillow, and the sound pack (python3 lib/fx_sounds.py sfx). Original clip is never changed."""
import json, os, subprocess, sys, tempfile
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); SOUNDS = "airhorn bassdrop boom impact whoosh riser scratch ding glitch coin stinger".split()
def probe(v):
    if not os.path.isfile(v): raise SystemExit("I can't find the clip '%s'. Give the real path to a clip, e.g. projects/<job>/outputs/<name>.mp4 (clip.mp4 in the example is a placeholder)." % v)
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,duration", "-of", "json", v], capture_output=True, text=True)
    if r.returncode or '"streams"' not in r.stdout: raise SystemExit("ffprobe could not read '%s' as a video: %s" % (v, r.stderr.strip()[-300:]))
    s = json.loads(r.stdout)["streams"]; vi = next(x for x in s if x["codec_type"] == "video")
    return int(vi["width"]), int(vi["height"]), any(x["codec_type"] == "audio" for x in s)
def parse(recipe):
    out = []
    for tok in [x.strip() for x in recipe.split(",") if x.strip()]:
        arg = ""
        if "=" in tok: tok, arg = tok.split("=", 1)
        name, _, rest = tok.partition("@"); parts = rest.split(":") if rest else []
        if not parts: raise SystemExit("missing @time in '%s'" % tok)
        out.append(dict(kind=name.strip().lower(), t=float(parts[0]), p=float(parts[1]) if len(parts) > 1 and parts[1] else None, arg=arg))
    return out
def preset(name, marks):
    r = []
    for m in marks:
        if name == "hype": r += [dict(kind="punch", t=m, p=None, arg=""), dict(kind="flash", t=m, p=None, arg=""), dict(kind="rgb", t=m, p=None, arg=""), dict(kind="impact", t=m, p=None, arg="")]
        elif name == "clutch": r += [dict(kind="riser", t=max(0, m - 2.0), p=None, arg=""), dict(kind="bassdrop", t=m, p=None, arg=""), dict(kind="punch", t=m, p=0.7, arg=""), dict(kind="shake", t=m, p=0.6, arg="")]
        elif name == "glitch": r += [dict(kind="rgb", t=m, p=0.4, arg=""), dict(kind="glitch", t=m, p=None, arg=""), dict(kind="shake", t=m, p=0.4, arg="")]
        else: raise SystemExit("unknown preset " + name)
    return r
def font(size):
    for p in ["/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Monaco.dfont", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", "/Library/Fonts/Courier New Bold.ttf"]:
        try: return ImageFont.truetype(p, size)
        except Exception: pass
    try: return ImageFont.load_default(size)
    except Exception: return ImageFont.load_default()
def led_panel(text, W, path):
    """A black digital display with glowing gold text, like a stadium scoreboard."""
    text = text.upper()[:28]; fs = max(28, int(W * 0.075)); f = font(fs)
    probe_im = Image.new("RGBA", (10, 10)); bb = ImageDraw.Draw(probe_im).textbbox((0, 0), text, font=f); tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pw, ph = min(W - 40, tw + fs * 2), th + fs; im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=fs // 4, fill=(4, 4, 4, 235), outline=(245, 166, 35, 255), width=max(2, fs // 18))
    for x in range(8, pw - 8, max(4, fs // 8)):  # LED dot grid
        for y in range(8, ph - 8, max(4, fs // 8)): d.point((x, y), fill=(40, 28, 8, 255))
    glow = Image.new("RGBA", (pw, ph), (0, 0, 0, 0)); gd = ImageDraw.Draw(glow); tx, ty = (pw - tw) // 2 - bb[0], (ph - th) // 2 - bb[1]
    gd.text((tx, ty), text, font=f, fill=(245, 166, 35, 255))
    from PIL import ImageFilter
    im = Image.alpha_composite(im, glow.filter(ImageFilter.GaussianBlur(fs // 6))); d = ImageDraw.Draw(im); d.text((tx, ty), text, font=f, fill=(255, 214, 120, 255))
    im.save(path)
def build(inp, outp, items, sfx_dir):
    W, H, has_a = probe(inp); tmp = tempfile.mkdtemp(); S = lambda e: ("+".join(e) or "0")
    zoom, shake, flash, rgb, disp, snd = [], [], [], [], [], []
    for it in items:
        k, t0 = it["kind"], it["t"]
        if k == "punch": d = it["p"] or 0.5; zoom.append("0.22*between(t,%g,%g)*(1-(t-%g)/%g)" % (t0, t0 + d, t0, d))
        elif k == "shake": d = it["p"] or 0.5; zoom.append("0.05*between(t,%g,%g)" % (t0, t0 + d)); shake.append((t0, d))
        elif k == "flash": flash.append("0.6*between(t,%g,%g)*(1-(t-%g)/0.2)" % (t0, t0 + 0.2, t0))
        elif k == "rgb": rgb.append((t0, it["p"] or 0.3))
        elif k == "display": disp.append((t0, it["p"] or 2.5, it["arg"] or "TAKEKASH"))
        elif k in SOUNDS: snd.append((k, t0, it["p"] if it["p"] is not None else 1.0))
        else: raise SystemExit("unknown effect '%s' (try punch shake flash rgb display or a sound: %s)" % (k, " ".join(SOUNDS)))
    inputs = ["-i", inp]; vf = []; cur = "0:v"
    z = "1+" + S(zoom)
    sx = "+".join("%g*sin(t*83)*between(t,%g,%g)" % (W * 0.012, a, a + d) for a, d in shake) or "0"; sy = "+".join("%g*cos(t*71)*between(t,%g,%g)" % (H * 0.008, a, a + d) for a, d in shake) or "0"
    if zoom:
        vf.append("[%s]scale=w='trunc(%d*(%s)/2)*2':h='trunc(%d*(%s)/2)*2':eval=frame,crop=%d:%d:x='(iw-ow)/2+%s':y='(ih-oh)/2+%s'[z]" % (cur, W, z, H, z, W, H, sx, sy)); cur = "z"
    if rgb:
        vf.append("[%s]%s[r]" % (cur, ",".join("rgbashift=rh=10:bh=-10:gv=4:enable='between(t,%g,%g)'" % (a, a + d) for a, d in rgb))); cur = "r"
    if flash:
        vf.append("[%s]eq=brightness='%s':eval=frame[f]" % (cur, S(flash))); cur = "f"
    for i, (a, d, text) in enumerate(disp):
        p = os.path.join(tmp, "led%d.png" % i); led_panel(text, W, p); inputs += ["-i", p]; n = len(inputs) // 2 - 1
        vf.append("[%s][%d:v]overlay=x=(W-w)/2:y=H*0.09:enable='between(t,%g,%g)'[d%d]" % (cur, n, a, a + d, i)); cur = "d%d" % i
    vf.append("[%s]format=yuv420p[vout]" % cur)
    af = []
    if has_a: af.append("[0:a]aresample=44100,volume=0.85[a0]"); labels = ["[a0]"]
    else: af.append("anullsrc=r=44100:cl=mono,atrim=0:1000[a0]"); labels = ["[a0]"]
    for i, (name, t0, vol) in enumerate(snd):
        wav = os.path.join(sfx_dir, name + ".wav")
        if not os.path.exists(wav): raise SystemExit("missing %s (run: python3 lib/fx_sounds.py %s)" % (wav, sfx_dir))
        inputs += ["-i", wav]; n = len(inputs) // 2 - 1
        af.append("[%d:a]volume=%g,adelay=%d|%d[s%d]" % (n, vol, int(t0 * 1000), int(t0 * 1000), i)); labels.append("[s%d]" % i)
    af.append("%samix=inputs=%d:normalize=0:duration=first:dropout_transition=0,alimiter=limit=0.95[aout]" % ("".join(labels), len(labels)))
    tmpo = outp + ".part.mp4"
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y"] + inputs + ["-filter_complex", ";".join(vf + af), "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", tmpo]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: sys.stderr.write(r.stderr[-1500:]); raise SystemExit(1)
    os.replace(tmpo, outp); print("fx done: %s (%d effects, %d sounds)" % (outp, len(items) - len(snd), len(snd)))
def main(a):
    if len(a) < 3: raise SystemExit(__doc__)
    sfx = os.path.join(os.path.dirname(HERE), "sfx"); marks = []; pre = None; rest = []; i = 0
    while i < len(a):
        if a[i] == "--sfx": sfx = a[i + 1]; i += 2
        elif a[i] == "--marks": marks = [float(x) for x in a[i + 1].split(",")]; i += 2
        elif a[i] == "--preset": pre = a[i + 1]; i += 2
        else: rest.append(a[i]); i += 1
    items = parse(rest[2]) if rest[2].strip() else []
    if pre: items += preset(pre, marks)
    if not os.path.isdir(sfx) or not os.listdir(sfx): subprocess.run([sys.executable, os.path.join(HERE, "fx_sounds.py"), sfx], check=True)
    build(rest[0], rest[1], items, sfx)
if __name__ == "__main__": main(sys.argv[1:])
