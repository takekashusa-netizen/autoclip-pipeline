"""Clip every best moment from the owner's own past live streams (Twitch / Kick VODs by default;
YouTube refuses downloads from datacenter runners, so YouTube streams run on the owner's Mac instead), on free GitHub Actions runners.

  python worker/owner_streams.py plan            -> writes a job matrix (one entry per <=60-min chunk)
  python worker/owner_streams.py clip VID START END
                                                -> downloads that chunk, skips it if it has no real
                                                   audio, runs the clip pipeline, leaves clips in
                                                   outputs/ for the workflow to save.

Audio rule (owner's request): a chunk is clipped only when it has an audio track whose loudness
shows real sound (mean > -50 dB and peak > -30 dB). Silent or audio-less chunks are skipped and
reported, never clipped.

Only the owner's channels are read (OWNER_CHANNELS below); nothing customer-related runs here.

Run ledger (Actions only): owner-clips/.state.json in the clip bucket records every chunk already clipped or
skipped, so the daily run only works on new stream time instead of re-clipping every past stream (which
re-spent AI and runner minutes on the same videos). A chunk that fails is retried on later runs, at most
MAX_TRIES times. Every run also writes owner-clips/last-run.json with each failed chunk and its reason, so
failures can be read from the bucket without opening the Actions logs.
"""
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECTS = os.path.join(ROOT, "projects")
OUTPUTS = os.path.join(ROOT, "outputs")
OWNER_CHANNELS = [c for c in os.environ.get(
    "OWNER_CHANNELS", "https://www.twitch.tv/takekashgaming/videos?filter=archives,https://kick.com/gtaxzombies/videos").split(",") if c.strip()]
CHUNK = int(os.environ.get("OWNER_CHUNK_SECONDS", "3600"))
MIN_LEN = 120                  # ignore streams shorter than 2 minutes
MAX_CHUNKS = 250               # GitHub matrix ceiling is 256
MAX_TRIES = 3                  # a chunk that keeps failing stops being retried after this many runs
STATE_KEY = "owner-clips/.state.json"
REPORT_KEY = "owner-clips/last-run.json"
VID_RE = re.compile(r"^[A-Za-z0-9_-]{6,40}$")


def log(m):
    print(f"[owner-streams] {m}", flush=True)


def ytdlp(*args, capture=True):
    # On the owner's own Mac only: use their own signed-in browser session (set by clip_my_streams.sh).
    own = ["--cookies-from-browser", os.environ["OWNER_COOKIES_BROWSER"]] if os.environ.get("OWNER_COOKIES_BROWSER") else []
    return subprocess.run([sys.executable, "-m", "yt_dlp", "--no-warnings", *own, *args],
                          capture_output=capture, text=True)


def local():
    """Owner's Mac: every past stream on every channel, one chunk after another, skipping chunks already done."""
    done_file = os.path.join(OUTPUTS, ".owner_streams_done.json")
    done = set(json.load(open(done_file))) if os.path.exists(done_file) else set()
    streams = list_streams()
    log(f"{len(streams)} stream(s) found")
    for s in streams:
        for start in range(0, s["duration"], CHUNK):
            end = min(start + CHUNK, s["duration"])
            name = f"{s['id']}-{start}"
            if name in done or (end - start < MIN_LEN and start > 0):
                continue
            try:
                clip(s["id"], start, end, s["src"])
            except SystemExit as e:
                log(f"{name}: {e} (moving on)")
                continue
            done.add(name)
            os.makedirs(OUTPUTS, exist_ok=True)
            json.dump(sorted(done), open(done_file, "w"))


def chunk_key(vid, start, end):
    # end is part of the key so a stream that was still growing gets its last chunk redone in full
    return f"{vid}:{int(start)}:{int(end)}"


def _bucket_ready():
    return all(os.environ.get(k) for k in ("BUCKET_ENDPOINT", "BUCKET_NAME", "BUCKET_ACCESS_KEY_ID", "BUCKET_SECRET_ACCESS_KEY"))


def load_state():
    """{"done": [chunk keys], "fails": {chunk key: count}}; empty when the bucket is unreachable."""
    empty = {"done": [], "fails": {}}
    if not _bucket_ready():
        return empty
    try:
        sys.path.insert(0, ROOT)
        from worker.actions_customer_job import bucket
        body = bucket().get_object(Bucket=os.environ["BUCKET_NAME"], Key=STATE_KEY)["Body"].read()
        st = json.loads(body)
        return {"done": list(st.get("done") or []), "fails": dict(st.get("fails") or {})}
    except Exception as e:  # first run, or bucket hiccup: plan everything rather than nothing
        log(f"state not loaded ({type(e).__name__}); planning all chunks")
        return empty


def _put_json(s3, key, obj):
    s3.put_object(Bucket=os.environ["BUCKET_NAME"], Key=key, Body=json.dumps(obj, indent=1).encode(),
                  ContentType="application/json")


def list_streams():
    out = []
    for ch in OWNER_CHANNELS:
        r = ytdlp("--flat-playlist", "-J", ch.strip())
        if r.returncode != 0:
            log(f"could not list {ch}: {r.stderr[-300:]}")
            continue
        for e in json.loads(r.stdout).get("entries") or []:
            vid, dur = e.get("id"), int(e.get("duration") or 0)
            if vid and VID_RE.match(vid) and dur >= MIN_LEN:
                src = e.get("url") or e.get("webpage_url") or ""
                if not src.startswith("http"):
                    src = f"https://www.twitch.tv/videos/{vid.lstrip('v')}" if "twitch" in ch else f"https://www.youtube.com/watch?v={vid}"
                out.append({"id": vid, "title": (e.get("title") or "")[:80], "duration": dur, "src": src})
    return out


def plan():
    only = os.environ.get("ONLY_VIDEOS", "").strip()
    streams = list_streams()
    if only:
        keep = {v.strip() for v in only.split(",")}
        streams = [s for s in streams if s["id"] in keep]
    state = load_state() if not only else {"done": [], "fails": {}}   # a manual re-run of named videos redoes them
    done, fails = set(state["done"]), state["fails"]
    matrix, skipped_done, gave_up = [], 0, []
    for s in streams:
        for start in range(0, s["duration"], CHUNK):
            end = min(start + CHUNK, s["duration"])
            if end - start < MIN_LEN and start > 0:      # fold a tiny tail into nothing
                continue
            key = chunk_key(s["id"], start, end)
            if key in done:
                skipped_done += 1
                continue
            if fails.get(key, 0) >= MAX_TRIES:
                gave_up.append(key)
                continue
            matrix.append({"vid": s["id"], "src": s["src"], "start": start, "end": end,
                           "name": f"{s['id']}-{start // 60:04d}m", "title": s["title"][:80]})
    matrix = matrix[:MAX_CHUNKS]
    log(f"{len(streams)} stream(s), {len(matrix)} new chunk(s), {skipped_done} already done, {len(gave_up)} given up after {MAX_TRIES} failures")
    for k in gave_up:
        log(f"  gave up: {k}")
    for s in streams:
        log(f"  {s['id']}  {s['duration'] // 60} min  {s['title']}")
    payload = json.dumps({"include": matrix})
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as f:
            f.write(f"matrix={payload}\ncount={len(matrix)}\n")
    else:
        print(payload)


def audio_ok(path):
    """True only if the file has an audio stream with real sound in it."""
    p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                        "stream=index", "-of", "csv=p=0", path], capture_output=True, text=True)
    if not p.stdout.strip():
        return False, "no audio track"
    v = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-map", "0:a:0",
                        "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    mean = re.search(r"mean_volume:\s*(-?[\d.]+|-inf)", v.stderr)
    peak = re.search(r"max_volume:\s*(-?[\d.]+|-inf)", v.stderr)
    if not mean or not peak or "inf" in mean.group(1) or "inf" in peak.group(1):
        return False, "audio track is silent"
    m, k = float(mean.group(1)), float(peak.group(1))
    if m <= -50 or k <= -30:
        return False, f"audio too quiet (mean {m} dB, peak {k} dB)"
    return True, f"audio ok (mean {m} dB, peak {k} dB)"


def clip(vid, start, end, url=None):
    if not VID_RE.match(vid):
        sys.exit("bad video id")
    start, end = int(start), int(end)
    job = f"owner-{vid}-{start // 60:04d}m".lower().replace("_", "-")
    raw_dir = os.path.join(PROJECTS, job, "raw")
    os.makedirs(raw_dir, exist_ok=True)
    src = os.path.join(raw_dir, "source.mp4")
    url = url or f"https://www.youtube.com/watch?v={vid}"
    if not re.match(r"^https://(www\.)?(twitch\.tv|kick\.com|youtube\.com)/", url):
        sys.exit("unsupported source")
    log(f"{job}: downloading {start // 60}-{end // 60} min")
    summary = {"job": job, "vid": vid, "start": start, "end": end, "key": chunk_key(vid, start, end),
               "audio": "", "title": os.environ.get("STREAM_TITLE", "")[:80], "status": "failed", "reason": ""}
    r = ytdlp("-f", "bv*[height<=1080]+ba/b[height<=1080]/b", "--merge-output-format", "mp4",
              "--download-sections", f"*{start}-{end}", "--force-keyframes-at-cuts",
              "-o", src, url)
    if r.returncode != 0 or not os.path.exists(src):
        tail = ((r.stderr or "") + (r.stdout or "")).strip()[-400:]
        _fail(summary, f"download failed (yt-dlp exit {r.returncode}): {tail}")
    ok, why = audio_ok(src)
    summary["audio"] = why
    if not ok:
        log(f"{job}: SKIPPED, {why}")
        summary["clips"] = 0
        summary["status"] = "skipped"
        _write_summary(summary)
        return
    log(f"{job}: {why}; clipping")
    os.makedirs(OUTPUTS, exist_ok=True)
    args = [os.path.join(ROOT, "clip_pipeline.sh"), job, os.environ.get("OWNER_FORMAT", "short-tiktok-raw"),
            "--clip-length", os.environ.get("OWNER_CLIP_LENGTH", "45"),
            "--clip-count", os.environ.get("OWNER_CLIPS_PER_HOUR", "6"),
            "--bonus-clips", os.environ.get("OWNER_BONUS_CLIPS", "4"),
            "--content-type", "gaming"]
    p = subprocess.run(args, cwd=ROOT, stderr=subprocess.PIPE, text=True)
    if p.stderr:
        sys.stderr.write(p.stderr)          # keep the full error in the job log as before
    files = sorted(f for f in os.listdir(OUTPUTS) if f.startswith(job + "__") and f.endswith(".final.mp4"))
    summary["clips"] = len(files)
    if p.returncode != 0 and not files:
        _fail(summary, f"clip pipeline exit {p.returncode}: {(p.stderr or '').strip()[-400:]}")
    if not files:      # not "ok": that would mark this hour as finished and it would never be clipped
        _fail(summary, "clips are waiting for a manual OK, so none were made (add --auto-approve above to let this job finish and post them)")
    summary["status"] = "ok"
    # keep titles/captions next to each clip if the pipeline wrote them
    for f in os.listdir(OUTPUTS):
        if f.startswith(job + "__") and not f.endswith(".final.mp4") and f.endswith((".json", ".txt", ".srt")):
            files.append(f)
    _write_summary(summary)
    log(f"{job}: {summary['clips']} clip(s)")
    shutil.rmtree(os.path.join(PROJECTS, job, "raw"), ignore_errors=True)


def _fail(summary, reason):
    summary["status"], summary["reason"] = "failed", reason
    summary.setdefault("clips", 0)
    _write_summary(summary)
    one_line = reason.replace("\n", " | ")[:300]
    print(f"::error title={summary['job']}::{one_line}", flush=True)
    sys.exit(f"{summary['job']}: {one_line}")


def _write_summary(s):
    os.makedirs(OUTPUTS, exist_ok=True)
    with open(os.path.join(OUTPUTS, f"{s['job']}__summary.json"), "w") as f:
        json.dump(s, f, indent=2)
    step = os.environ.get("GITHUB_STEP_SUMMARY")
    if step:
        with open(step, "a") as f:
            note = s.get("audio") or s.get("reason", "")[:120].replace("|", "/").replace("\n", " ")
            f.write(f"| {s['job']} | {note} | {s.get('clips', 0)} |\n")


def publish(art_dir):
    """Upload the newest clips to the bucket and hand them to takekash.com, which schedules them 3 a day with the
    free-clips call to action (lib/autopost.cjs). The site dedupes by clip id, so re-runs are harmless."""
    import glob, urllib.request
    sys.path.insert(0, ROOT)
    from worker.actions_customer_job import bucket, oidc_token
    titles, summaries = {}, []
    for sj in glob.glob(os.path.join(art_dir, "**", "*__summary.json"), recursive=True):
        try:
            s = json.load(open(sj)); titles[s["job"]] = s.get("title", ""); summaries.append(s)
        except Exception:
            pass
    # a chunk that was planned but left no summary timed out or crashed before reporting: count it as a failure
    seen = {s.get("key") for s in summaries}
    try:
        planned = json.loads(os.environ.get("PLANNED_MATRIX") or "{}").get("include") or []
    except ValueError:
        planned = []
    for m in planned:
        key = chunk_key(m["vid"], m["start"], m["end"])
        if key not in seen:
            summaries.append({"key": key, "job": m.get("name"), "status": "failed",
                              "reason": "no result: the job timed out, was cancelled or crashed before reporting"})
    s3, b = bucket(), os.environ["BUCKET_NAME"]
    record_run(s3, summaries)
    files = sorted(glob.glob(os.path.join(art_dir, "**", "owner-*.final.mp4"), recursive=True))
    files = files[-int(os.environ.get("PUBLISH_MAX", "18")):]
    if not files:
        log("publish: no clips this run"); return
    clips = []
    for f in files:
        name = os.path.basename(f); key = f"owner-clips/{name}"
        s3.upload_file(f, b, key, ExtraArgs={"ContentType": "video/mp4"})
        url = s3.generate_presigned_url("get_object", Params={"Bucket": b, "Key": key}, ExpiresIn=7 * 86400 - 3600)
        print(f"::add-mask::{url}", flush=True)
        job = name.split("__")[0]
        clips.append({"contentId": name[:-len(".final.mp4")], "mediaUrl": url, "title": titles.get(job, "")})
    site = os.environ.get("SITE_URL", "https://takekash.com").rstrip("/")
    req = urllib.request.Request(f"{site}/api/engine-posts", data=json.dumps({"clips": clips}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {oidc_token()}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        log(f"publish: {r.read().decode()[:200]}")


def merge_state(state, summaries):
    """Fold one run's chunk summaries into the saved state. Pure, so it is unit-tested."""
    done, fails = set(state.get("done") or []), dict(state.get("fails") or {})
    failed = []
    for s in summaries:
        key = s.get("key")
        if not key:
            continue
        if s.get("status") in ("ok", "skipped"):
            done.add(key); fails.pop(key, None)
        else:
            fails[key] = fails.get(key, 0) + 1
            failed.append({"chunk": key, "job": s.get("job"), "tries": fails[key], "reason": s.get("reason", "")})
    return {"done": sorted(done), "fails": fails}, failed


def record_run(s3, summaries):
    import datetime
    state, failed = merge_state(load_state(), summaries)
    _put_json(s3, STATE_KEY, state)
    counts = {k: sum(1 for s in summaries if s.get("status") == k) for k in ("ok", "skipped", "failed")}
    report = {"run_id": os.environ.get("GITHUB_RUN_ID", ""), "finished": datetime.datetime.utcnow().isoformat() + "Z",
              "chunks": counts, "failed": failed, "done_total": len(state["done"])}
    _put_json(s3, REPORT_KEY, report)
    log(f"run ledger: {counts}, {len(state['done'])} chunk(s) done in total")
    for f in failed:
        log(f"  failed {f['chunk']} (try {f['tries']}): {f['reason'][:200]}")


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "local":
        local()
    elif len(sys.argv) >= 2 and sys.argv[1] == "plan":
        plan()
    elif len(sys.argv) == 3 and sys.argv[1] == "publish":
        publish(sys.argv[2])
    elif len(sys.argv) in (5, 6) and sys.argv[1] == "clip":
        clip(*sys.argv[2:])
    else:
        sys.exit(__doc__)
