"""Word-timed captions on a finished customer clip: three words at a time, Poppins, above the app buttons.
Same look as the crew engine (agents/clipper.py), so every customer clip matches whichever engine made it."""
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def words_of(script_path):
    segs = json.load(open(script_path)).get("kept_segments", [])
    return [w for s in segs for w in (s.get("words") or []) if w["end"] > w["start"] >= 0]


def burn(final, script_path):
    """Caption one clip in place. True when captions are on it. A failure keeps the clip as it was."""
    import sys
    sys.path.insert(0, os.path.join(ROOT, "lib"))
    from agents.clipper import caption_style, cues
    from content_filter import clean_text
    from studio.common import font, write_srt
    srt, out = final + ".srt", final + ".cap.mp4"
    try:
        words = words_of(script_path)
        if not words:
            return False
        write_srt([{**c, "text": clean_text(c["text"])} for c in cues(words)], srt)
        q = lambda p: p.replace("\\", "/").replace(":", "\\:").replace("'", "")
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", final, "-vf",
                        f"subtitles=filename='{q(srt)}':fontsdir='{q(os.path.dirname(font('Black')))}':force_style='{caption_style()}'",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "copy",
                        "-movflags", "+faststart", out], check=True, timeout=900)
        os.replace(out, final)
        return True
    except Exception as e:
        print(f"[captions] not added: {type(e).__name__}", flush=True)   # no clip text here: customer logs are public
        return False
    finally:
        for p in (srt, out):
            if os.path.exists(p):
                os.remove(p)


def burn_all(files, projects):
    done = 0
    for f in files:
        clip = os.path.basename(f).replace(".final.mp4", "")
        done += burn(f, os.path.join(projects, clip, "rough-cut", "script.json"))
    return done
