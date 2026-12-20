#!/usr/bin/env python3
"""vod_scout: find the dead space in a video and keep only the live parts.

  vod_scout.py trim  FILE [--out OUT]   cut dead space out of a video you already have (no re-encode, fast)
  vod_scout.py scout URL JOB            grab the tiny audio-only stream first, find the live parts, then
                                        download ONLY those parts in full quality (dead space is never downloaded)
  vod_scout.py map   FILE               print the live/dead plan without changing anything

Dead space = stretches with no real sound (silence, muted, AFK) longer than DEAD_MIN seconds.
Tune with env vars: DEAD_DB (default -38), DEAD_MIN (default 8), PAD (default 3), MIN_LIVE (default 15), JOIN (default 10).
Standard library only. Needs ffmpeg/ffprobe (and yt-dlp for scout).
"""
import json, os, re, subprocess, sys, tempfile

DEAD_DB = float(os.environ.get("DEAD_DB", "-38"))
DEAD_MIN = float(os.environ.get("DEAD_MIN", "8"))
PAD = float(os.environ.get("PAD", "3"))
MIN_LIVE = float(os.environ.get("MIN_LIVE", "15"))
JOIN = float(os.environ.get("JOIN", "10"))

def run(cmd, **kw):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, **kw)

def duration(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path])
    return float(r.stdout.strip())

def live_ranges(path, total=None):
    """Return [(start, end)] of live (non-silent) stretches, padded and merged."""
    total = total or duration(path)
    r = run(["ffmpeg", "-nostats", "-hide_banner", "-vn", "-i", path, "-ac", "1", "-ar", "8000",
             "-af", "silencedetect=noise=%gdB:d=%g" % (DEAD_DB, DEAD_MIN), "-f", "null", "-"])
    dead, start = [], None
    for line in r.stderr.splitlines():
        m = re.search(r"silence_start: (-?[\d.]+)", line)
        if m: start = max(0.0, float(m.group(1)))
        m = re.search(r"silence_end: ([\d.]+)", line)
        if m and start is not None:
            dead.append((start, float(m.group(1)))); start = None
    if start is not None: dead.append((start, total))   # silent until the end
    live, pos = [], 0.0
    for ds, de in dead:
        if ds > pos: live.append((pos, ds))
        pos = max(pos, de)
    if pos < total: live.append((pos, total))
    live = [(max(0.0, s - PAD), min(total, e + PAD)) for s, e in live]
    merged = []
    for s, e in live:                                # join live stretches separated by short gaps
        if merged and s - merged[-1][1] <= JOIN: merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else: merged.append((s, e))
    return [(s, e) for s, e in merged if e - s >= MIN_LIVE], total

def summary(live, total):
    kept = sum(e - s for s, e in live)
    return "%d live parts | keep %s of %s | dead space %s (%.0f%%)" % (
        len(live), hms(kept), hms(total), hms(total - kept), 100.0 * (total - kept) / max(total, 1))

def hms(sec):
    sec = int(sec); return "%d:%02d:%02d" % (sec // 3600, sec % 3600 // 60, sec % 60)

def write_map(path, live, total):
    out, t = [], 0.0
    for s, e in live:
        out.append({"orig_start": round(s, 2), "orig_end": round(e, 2), "new_start": round(t, 2)}); t += e - s
    mp = os.path.splitext(path)[0] + ".trim_map.json"
    json.dump({"original_seconds": round(total, 2), "kept_seconds": round(t, 2), "parts": out}, open(mp, "w"), indent=1)
    return mp

def concat(parts_spec, out):
    """parts_spec: list of (file, inpoint, outpoint or None). Stream copy, no re-encode."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        for p, a, b in parts_spec:
            f.write("file '%s'\n" % p.replace("'", "'\\''"))
            if a is not None: f.write("inpoint %.3f\n" % a)
            if b is not None: f.write("outpoint %.3f\n" % b)
        lst = f.name
    r = run(["ffmpeg", "-y", "-nostats", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
             "-c", "copy", "-avoid_negative_ts", "make_zero", out])
    os.unlink(lst)
    if r.returncode: raise SystemExit("ffmpeg concat failed: " + r.stderr[-400:])

def cmd_map(path):
    live, total = live_ranges(path)
    print(summary(live, total))
    for s, e in live[:40]: print("  live %s - %s" % (hms(s), hms(e)))
    if len(live) > 40: print("  ... and %d more" % (len(live) - 40))

def cmd_trim(path, out=None):
    live, total = live_ranges(path)
    print(summary(live, total))
    if not live: raise SystemExit("nothing live found; left the file alone")
    if total - sum(e - s for s, e in live) < 30: print("under 30 seconds of dead space; left the file alone"); return
    out = out or os.path.splitext(path)[0] + ".trimmed.mp4"
    concat([(os.path.abspath(path), s, e) for s, e in live], out)
    print("wrote", out, "| map:", write_map(out, live, total))

def cmd_scout(url, job):
    import yt_dlp
    raw = os.path.join("projects", job, "raw"); os.makedirs(raw, exist_ok=True)
    aud = os.path.join(raw, "audio_scout")
    with yt_dlp.YoutubeDL({"format": "audio_only/worstaudio/worst", "outtmpl": aud + ".%(ext)s", "quiet": True,
                           "no_warnings": True, "concurrent_fragment_downloads": 4}) as y:
        info = y.extract_info(url, download=True); afile = y.prepare_filename(info)
    live, total = live_ranges(afile, info.get("duration"))
    print(summary(live, total))
    parts = []
    for i, (s, e) in enumerate(live):
        p = os.path.join(raw, "live_%04d.mp4" % i)
        o = {"format": "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best", "outtmpl": p, "quiet": True,
             "no_warnings": True, "merge_output_format": "mp4", "concurrent_fragment_downloads": 4,
             "download_ranges": (lambda a, b: (lambda info, ydl: [{"start_time": a, "end_time": b}]))(s, e),
             "force_keyframes_at_cuts": False}
        with yt_dlp.YoutubeDL(o) as y: y.download([url])
        parts.append((os.path.abspath(p), None, None)); print("  got live part %d/%d (%s-%s)" % (i + 1, len(live), hms(s), hms(e)))
    out = os.path.join(raw, "source.mp4"); concat(parts, out)
    for p, _, _ in parts: os.unlink(p)
    os.unlink(afile); print("wrote", out, "| map:", write_map(out, live, total))

def _bot(status, doing, step=""):  # kashbots: report to the Kash Bots list; never lets a report problem break the scout
    try:
        kb = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kashbot.sh")
        if os.path.exists(kb):
            subprocess.Popen(["bash", kb, "Dead Space Scout", "Finds the dead space in a video (silence, muted, AFK) and keeps only the live parts, so dead stretches are never downloaded or cut.", status, doing, step],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass

if __name__ == "__main__":
    a = sys.argv[1:]
    _bot("working", "Looking for dead space", " ".join(a)[:200])
    if len(a) >= 2 and a[0] == "map": cmd_map(a[1])
    elif len(a) >= 2 and a[0] == "trim": cmd_trim(a[1], a[a.index("--out") + 1] if "--out" in a else None)
    elif len(a) >= 3 and a[0] == "scout": cmd_scout(a[1], a[2])
    else: print(__doc__)
    if a[:1] in (["map"], ["trim"], ["scout"]): _bot("idle", "Finished " + a[0], " ".join(a)[:200])
