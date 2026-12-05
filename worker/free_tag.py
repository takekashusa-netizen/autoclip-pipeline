"""Free-sample tag for clips made on someone's free trial: a small "takekash.com" pill in the corner and a
"Clipped free at takekash.com" card for the last 2.5 s. Paid clips (any plan, Clip Club, referral clips) never
get it: the site only sets ticket "wm" for free-trial jobs. Every free clip posted anywhere advertises the service.
"""
import json, os, pathlib, subprocess

ASSETS = pathlib.Path(__file__).resolve().parent.parent / "assets"

def _probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,codec_type",
                        "-of", "json", str(path)], capture_output=True, text=True, check=True)
    j = json.loads(r.stdout)
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    return int(v["width"]), int(v["height"]), float(j["format"]["duration"]), any(s["codec_type"] == "audio" for s in j["streams"])

def filter_graph(W, H, D):
    corner_w = int(W * (0.30 if H >= W else 0.16)) // 2 * 2
    end_w = int(W * (0.80 if H >= W else 0.45)) // 2 * 2
    margin = int(min(W, H) * 0.035)
    end_at = max(0.0, D - 2.5)
    return (f"[1:v]scale={corner_w}:-1,format=rgba,colorchannelmixer=aa=0.85[c];"
            f"[2:v]scale={end_w}:-1,format=rgba[e];"
            f"[0:v][c]overlay=x=W-w-{margin}:y={margin}:shortest=1[v1];"
            f"[v1][e]overlay=x=(W-w)/2:y=H*0.72:shortest=1:enable='gte(t,{end_at:.2f})'[v]")

def stamp(src):
    """Stamp one clip in place. Returns True on success; on any failure the clean clip is kept (never lose a delivery)."""
    src = pathlib.Path(src)
    try:
        W, H, D, has_audio = _probe(src)
        out = src.with_name(src.stem + ".tagged.mp4")
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
               "-loop", "1", "-i", str(ASSETS / "wm_free_corner.png"), "-loop", "1", "-i", str(ASSETS / "wm_free_end.png"),
               "-filter_complex", filter_graph(W, H, D), "-map", "[v]"]
        cmd += (["-map", "0:a", "-c:a", "copy"] if has_audio else [])
        cmd += ["-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-shortest", "-t", f"{D:.3f}",
                "-movflags", "+faststart", "-metadata", "comment=Clipped free at takekash.com", str(out)]
        subprocess.run(cmd, check=True, timeout=600)
        os.replace(out, src)
        return True
    except Exception as e:
        print(f"[free-tag] skipped {src.name}: {type(e).__name__}", flush=True)
        return False
