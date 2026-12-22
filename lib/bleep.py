#!/usr/bin/env python3
"""bleep.py - censor profanity in a clip so it doesn't get demonetized.

Transcribes the clip with word-level timestamps (faster-whisper, already in the
pipeline venv), finds the flagged words, mutes exactly those moments and lays a
funny censor sound (boing, quack, honk, sad wah-wah, record scratch) over them. Video is copied untouched; everything else in the audio
stays as it was. The original file is never modified.

  python3 lib/bleep.py CLIP.mp4                      -> CLIP.bleeped.mp4
  python3 lib/bleep.py CLIP.mp4 OUT.mp4
  python3 lib/bleep.py CLIP.mp4 --dry                -> only list what it would bleep
  python3 lib/bleep.py CLIP.mp4 --extra word1,word2  -> also bleep these words
  python3 lib/bleep.py CLIP.mp4 --keep damn,hell     -> never bleep these
  python3 lib/bleep.py CLIP.mp4 --sound quack        -> boing|quack|honk|wawa|scratch|beep|random
  python3 lib/bleep.py CLIP.mp4 --board celebration,pops  -> random sounds from your soundboard
  python3 lib/bleep.py CLIP.mp4 --sound-file my.wav  -> use your own soundboard sound
  python3 lib/bleep.py CLIP.mp4 --pad 0.10           -> padding (seconds) each side of a word
  python3 lib/bleep.py CLIP.mp4 --model medium.en    -> bigger model = better timing, slower
  python3 lib/bleep.py CLIP.mp4 --transcript t.json  -> reuse words [{word,start,end}]
  python3 lib/bleep.py DIR/                          -> every .mp4 in the folder

It also writes CLIP.bleeps.json (what was bleeped and when) so you can check it.
"""
import argparse, json, os, re, subprocess, sys

# Whole-word patterns (so "class", "assist", "Scunthorpe" never trigger).
BASE = [
    r"f+u+c+k\w*", r"mother\s*f\w*", r"mf+", r"mfer\w*", r"fck\w*", r"f+u+k+\w*",
    r"sh+i+t+\w*", r"bullshit\w*", r"bitch\w*", r"bastard\w*",
    r"asshole\w*", r"a+ss+hat\w*", r"dumbass\w*", r"jackass\w*", r"badass\w*",
    r"dick\w*", r"cock\w*", r"pussy\w*", r"pussies", r"cunt\w*", r"twat\w*",
    r"whore\w*", r"slut\w*", r"hoe", r"hoes", r"prick\w*",
    r"nigg\w*", r"fag+\w*", r"retard\w*",
]
# Mild words YouTube generally tolerates; left alone unless you add them with --extra.
MILD = {"damn", "hell", "crap", "ass", "piss", "pissed"}


def norm(w):
    return re.sub(r"[^a-z0-9']", "", w.lower()).strip("'")


def build_matcher(extra, keep):
    pats = [re.compile(r"^%s$" % p) for p in BASE]
    ex = {norm(x) for x in extra if x.strip()}
    kp = {norm(x) for x in keep if x.strip()}

    def is_bad(word):
        n = norm(word)
        if not n or n in kp:
            return False
        if n in ex:
            return True
        if n in MILD:
            return False
        return any(p.match(n) for p in pats)
    return is_bad


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise SystemExit("I can't read the clip '%s'. Check the path." % path)


def has_audio(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                        "stream=index", "-of", "csv=p=0", path], capture_output=True, text=True)
    return bool(r.stdout.strip())


def transcribe(path, model_name):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise SystemExit("faster_whisper isn't installed in this Python. Run it inside venv_pipeline.")
    cpu = os.cpu_count() or 4
    model = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=cpu)
    # No VAD filter: it can clip the very short sweary words we are hunting for.
    segs, _ = model.transcribe(path, word_timestamps=True, vad_filter=False,
                               condition_on_previous_text=False, language="en")
    words = []
    for s in segs:
        for w in (s.words or []):
            words.append({"word": w.word.strip(), "start": float(w.start), "end": float(w.end)})
    return words


def merge(spans, gap=0.05):
    spans = sorted(spans)
    out = []
    for a, b in spans:
        if out and a <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


SR = 44100
SOUNDS = ["boing", "quack", "honk", "wawa", "scratch", "beep"]


def synth(kind, dur):
    """Original synthesized censor sounds (no samples, nothing copyrighted)."""
    import numpy as np
    n = int(SR * dur)
    t = np.arange(n) / SR
    fade = np.minimum(1, np.minimum(t / 0.004, (dur - t) / 0.01))
    if kind == "boing":
        f = 180 + 520 * np.exp(-6 * t) + 90 * np.sin(2 * np.pi * 14 * t) * np.exp(-3 * t)
        y = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-2.2 * t)
        y += 0.3 * np.sin(4 * np.pi * np.cumsum(f) / SR) * np.exp(-3 * t)
    elif kind == "quack":
        f0 = 260 - 90 * (t % 0.28) / 0.28
        y = np.zeros(n)
        for k in range(1, 24):
            y += np.exp(-((k * 200 - 1000) / 550.0) ** 2) * np.sin(2 * np.pi * k * np.cumsum(f0) / SR) / k ** 0.3
        y *= (1 - ((t % 0.28) / 0.28) ** 2) * (0.6 + 0.4 * np.sin(np.pi * np.minimum(1, (t % 0.28) / 0.05)))
    elif kind == "honk":
        y = np.zeros(n)
        for f in (466.0, 587.0, 698.0):
            for k in range(1, 9):
                y += np.sin(2 * np.pi * k * f * t) / k
        y *= (1 + 0.15 * np.sin(2 * np.pi * 9 * t))
    elif kind == "wawa":
        notes = [311.0, 294.0, 277.0, 247.0]
        seg = dur / len(notes)
        idx = np.minimum((t / seg).astype(int), len(notes) - 1)
        f = np.array(notes)[idx] * (1 + 0.02 * np.sin(2 * np.pi * 6 * t))
        ph = np.cumsum(f) / SR
        y = sum(np.sin(2 * np.pi * k * ph) / k for k in range(1, 8))
        y *= 0.5 + 0.5 * np.abs(np.sin(np.pi * t / seg))
    elif kind == "scratch":
        rng = np.random.default_rng(7)
        sweep = 600 + 500 * np.sin(2 * np.pi * 5 * t) * np.exp(-2 * t)
        saw = ((np.cumsum(sweep) / SR) % 1) * 2 - 1
        y = 0.6 * saw + 0.4 * rng.standard_normal(n) * (0.5 + 0.5 * np.sin(2 * np.pi * 11 * t))
    else:
        y = np.sin(2 * np.pi * 1000 * t)
    y = y * fade
    m = np.abs(y).max() or 1
    return (0.6 * y / m).astype("float32")


def write_wav(path, y):
    import wave
    import numpy as np
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())


def render(src, dst, spans, dur, sound, sound_file, tmpdir, board=None):
    # Mute the original during each span and play a censor sound over it.
    ins, parts, labels = [], [], []
    mute = "+".join("between(t,%.3f,%.3f)" % (a, b) for a, b in spans)
    for i, (a, b) in enumerate(spans):
        if board:
            import random
            ins += ["-i", random.choice(board)]
        elif sound_file:
            ins += ["-i", sound_file]
        else:
            kind = SOUNDS[(i % (len(SOUNDS) - 1))] if sound == "random" else sound
            p = os.path.join(tmpdir, "bleep_%d.wav" % i)
            write_wav(p, synth(kind, b - a))
            ins += ["-i", p]
        ms = int(a * 1000)
        parts.append("[%d:a]aformat=sample_rates=44100:channel_layouts=stereo,"
                     "atrim=0:%.3f,%sadelay=%d|%d,apad[s%d]" % (i + 1, b - a, "volume=2.2," if board else "", ms, ms, i))
        labels.append("[s%d]" % i)
    fc = ("[0:a]aformat=sample_rates=44100:channel_layouts=stereo,"
          "volume=enable='%s':volume=0[m];" % mute) + ";".join(parts) + ";"
    fc += "[m]%samix=inputs=%d:duration=first:dropout_transition=0,volume=%d,alimiter=limit=0.95[a]" % (
        "".join(labels), len(spans) + 1, len(spans) + 1)
    tmp = dst + ".part.mp4"
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", src] + ins + [
        "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
        "-b:a", "192k", "-movflags", "+faststart", tmp]
    r = subprocess.run(cmd)
    if r.returncode != 0:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise SystemExit("ffmpeg failed while rendering the bleeps.")
    os.replace(tmp, dst)


def board_paths(a):
    """Paths of soundboard sounds to pick from, if --board was given."""
    if not a.board:
        return None
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import soundboard
    m = soundboard.match(soundboard.load(), cat=a.board if a.board != "all" else None,
                         tag=a.board_tag, max_len=a.board_max, min_len=0.15)
    if not m:
        raise SystemExit("No sounds in the soundboard match '%s'. Try: python3 lib/soundboard.py cats" % a.board)
    return [soundboard.path_of(x) for x in m]


def do_one(src, dst, a):
    if not has_audio(src):
        print("skip (no audio):", src)
        return
    dur = probe_duration(src)
    if a.transcript:
        words = json.load(open(a.transcript))
    else:
        words = transcribe(src, a.model)
    is_bad = build_matcher(a.extra.split(","), a.keep.split(","))
    hits, spans = [], []
    for w in words:
        if is_bad(w["word"]):
            s, e = max(0.0, w["start"] - a.pad), min(dur, w["end"] + a.pad)
            if e - s < 0.30:
                e = min(dur, s + 0.30)
            hits.append({"word": w["word"], "start": round(s, 2), "end": round(e, 2)})
            spans.append((s, e))
    log = os.path.splitext(dst)[0] + ".json"
    json.dump({"source": os.path.basename(src), "bleeps": hits, "words_heard": len(words)},
              open(log, "w"), indent=1)
    if not hits:
        print("%s: nothing to bleep (%d words heard)" % (os.path.basename(src), len(words)))
        return
    print("%s: %d bleep(s)" % (os.path.basename(src), len(hits)))
    for h in hits:
        print("   %7.2fs  %s" % (h["start"], h["word"]))
    if a.dry:
        return
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        render(src, dst, merge(spans), dur, a.sound, a.sound_file, td, board_paths(a))
    print("   wrote", dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inp")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--extra", default="")
    ap.add_argument("--keep", default="")
    ap.add_argument("--pad", type=float, default=0.08)
    ap.add_argument("--model", default="small.en")
    ap.add_argument("--transcript")
    ap.add_argument("--sound", default="random",
                    help="boing, quack, honk, wawa, scratch, beep or random (default: random mix)")
    ap.add_argument("--board", help="pick random sounds from the soundboard, e.g. celebration,pops or all")
    ap.add_argument("--board-tag", help="only soundboard sounds with this tag")
    ap.add_argument("--board-max", type=float, default=1.6, help="max length of a soundboard sound (s)")
    ap.add_argument("--sound-file", help="your own sound (wav/mp3) to play over every bleep")
    a = ap.parse_args()
    if os.path.isdir(a.inp):
        for f in sorted(os.listdir(a.inp)):
            if f.lower().endswith(".mp4") and ".bleeped" not in f:
                src = os.path.join(a.inp, f)
                dst = os.path.splitext(src)[0] + ".bleeped.mp4"
                lg = os.path.splitext(dst)[0] + ".json"
                if os.path.exists(lg) and not a.dry:
                    try:
                        nb = len(json.load(open(lg)).get("bleeps", []))
                    except Exception:
                        nb = -1
                    if nb == 0 or (nb > 0 and os.path.exists(dst)):
                        print("already done:", f)
                        continue
                try:
                    do_one(src, dst, a)
                except (Exception, SystemExit) as e:
                    print("!! FAILED %s: %s  (continuing with the next clip)" % (f, e))
                    open(os.path.join(a.inp, "bleep_errors.txt"), "a").write("%s: %s\n" % (f, e))
        return
    if not os.path.exists(a.inp):
        raise SystemExit("I can't find the clip '%s'. Check the path." % a.inp)
    dst = a.out or os.path.splitext(a.inp)[0] + ".bleeped.mp4"
    do_one(a.inp, dst, a)


if __name__ == "__main__":
    main()
