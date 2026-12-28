#!/usr/bin/env python3
"""lib/yt_loader.py -- load finished, labeled clips onto YouTube with SEO-ready metadata. No approvals.

Scans outputs/clips/<label>/<date>_<title>/NN.mp4 (written by link_inbox.sh / organize_output.py),
builds the title, description and tags for each clip (lib/youtube_publish.py generators, game from the folder label),
uploads it, and records it in outputs/clips/uploaded_youtube.json so nothing uploads twice.

  python3 lib/yt_loader.py --dry-run          show what would upload, upload nothing
  python3 lib/yt_loader.py                    upload up to --max clips (default 5 per run)
  python3 lib/yt_loader.py --max 10 --privacy public

Privacy: env YT_PRIVACY or --privacy (default "public"). If the Google project is not audited YouTube forces
uploads private no matter what is asked; that is a YouTube rule, not a bug here.
Clips whose title names someone's legal trouble are skipped, same hold as the site's autopilot.
Needs the one-time YouTube sign-in on the Mac (youtube_token.pickle). Without it the run stops and says so.
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))
import youtube_publish as yp  # noqa: E402

CLIPS = os.path.join(ROOT, "outputs", "clips")
LEDGER = os.path.join(CLIPS, "uploaded_youtube.json")
GAME_BY_LABEL = {"warzone": "Warzone", "apex": "Apex Legends", "nba-2k": "NBA 2K", "mw4": "Modern Warfare 4"}
LEGAL_RE = re.compile(r"\b(arrest(ed)?|indict(ed|ment)?|lawsuit|sued|charged|convicted|jail|prison|murder|rape|assault|"
                      r"allegation|accused|trial|police)\b", re.I)


def load_ledger():
    try:
        return json.load(open(LEDGER))
    except Exception:
        return {}


def save_ledger(d):
    os.makedirs(CLIPS, exist_ok=True)
    json.dump(d, open(LEDGER, "w"), indent=2)


def find_clips():
    for mpath in sorted(glob.glob(os.path.join(CLIPS, "*", "*", "manifest.json"))):
        d = os.path.dirname(mpath)
        m = json.load(open(mpath))
        label = m.get("label") or os.path.basename(os.path.dirname(d))
        for f in sorted(glob.glob(os.path.join(d, "[0-9][0-9].mp4"))):
            yield f, m, label


def extras(path, short):
    """Optional captions (NN.srt next to the clip) and a thumbnail (NN.jpg, or a frame grab for long clips).
    Captions are normally burned into the video already, so an .srt only exists if one was made on purpose."""
    base = path[:-4]
    srt = base + ".srt" if os.path.exists(base + ".srt") else None
    thumb = base + ".jpg" if os.path.exists(base + ".jpg") else None
    if not thumb and not short:  # Shorts ignore custom thumbnails; longer clips get a frame at ~40%
        try:
            import subprocess
            dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                                       capture_output=True, text=True, timeout=30).stdout.strip() or 0)
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(dur * 0.4), "-i", path, "-frames:v", "1",
                            "-vf", "scale=1280:-2", base + ".jpg"], timeout=60)
            thumb = base + ".jpg" if os.path.exists(base + ".jpg") else None
        except Exception:
            thumb = None
    return srt, thumb


def metadata(path, manifest, label):
    n = int(os.path.basename(path)[:2])
    src_title = manifest.get("title") or ""
    game = GAME_BY_LABEL.get(label)
    content_type = "podcast" if label == "podcast" else "gaming"
    info = (manifest.get("clips") or [{}] * n)[n - 1] if n <= len(manifest.get("clips") or []) else {}
    # the clip's own words make the title; the source title is the fallback
    text = re.sub(r"\s+", " ", info.get("text") or src_title).strip()
    clip = {"text": text, "has_impact": bool(info.get("has_impact"))}
    short = (info.get("duration") or 0) and info["duration"] <= 180 and info.get("vertical") is not False
    title = yp.generate_title(clip, content_type, game)
    if n > 1 and title.lower() == yp.generate_title(clip, content_type, game).lower():
        title = f"{title[:88]} #{n}"
    desc = yp.generate_description(clip, source_title=src_title or None, content_type=content_type, game_hint=game)
    tags = yp.generate_tags(clip, content_type, game)
    if short:  # Shorts shelf eligibility
        if "#shorts" not in title.lower():
            title = (title[:91] + " #Shorts") if len(title) > 91 else f"{title} #Shorts"
        desc = desc.rstrip() + " #Shorts"
        tags = tags + ["shorts"]
    desc += "\n\nMore clips: https://takekash.com"
    return title[:100], desc, tags[:15], bool(short)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max", type=int, default=5)
    ap.add_argument("--privacy", default=os.environ.get("YT_PRIVACY", "public"), choices=["public", "unlisted", "private"])
    a = ap.parse_args()

    ledger = load_ledger()
    todo = [(f, m, l) for f, m, l in find_clips() if os.path.relpath(f, CLIPS) not in ledger]
    print(f"{len(todo)} clip(s) waiting, uploading up to {a.max}")
    done = 0
    for f, m, label in todo:
        if done >= a.max:
            break
        key = os.path.relpath(f, CLIPS)
        title, desc, tags, short = metadata(f, m, label)
        if LEGAL_RE.search(m.get("title") or "") or LEGAL_RE.search(title):
            ledger[key] = {"skipped": "legal-trouble hold"}
            print(f"HOLD  {key}  ({title})")
            continue
        print(f"{'DRY ' if a.dry_run else 'UP   '} {key}\n      title: {title}\n      tags: {', '.join(tags[:6])}")
        if a.dry_run:
            done += 1
            continue
        try:
            srt, thumb = extras(f, short)
            r = yp.upload_video(f, title, desc, tags, privacy_status=a.privacy, srt_path=srt, thumbnail_path=thumb)
        except Exception as e:  # stop on auth/quota problems, keep what already went up
            print(f"STOP  {e}")
            break
        ledger[key] = {"video_id": r["video_id"], "url": r["url"], "title": title, "privacy": a.privacy}
        save_ledger(ledger)
        done += 1
    if not a.dry_run:
        save_ledger(ledger)
    print(f"done: {done}")


if __name__ == "__main__":
    main()
