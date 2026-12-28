#!/usr/bin/env python3
"""
lib/organize_output.py <job> [--title "video title"] [--date YYYY-MM-DD]

Moves outputs/<job>.final.mp4 or outputs/<job>__clip*.final.mp4 into
outputs/clips/<date>_<title-slug>/01.mp4, 02.mp4, ... — so finished clips
are organized by when/what instead of an opaque job hash.

If --title isn't given, tries to read it from the job's job.json (which
fetch_url.py doesn't currently store there — pass --title explicitly from
the watcher, which does have it from yt-dlp's metadata).
"""
import argparse
import json
import os
import re
import shutil
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUTS = os.path.join(ROOT, "outputs")


def slugify(text, max_len=60):
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    text = text.strip("-")
    return text[:max_len] or "untitled"


def find_outputs(job):
    single = os.path.join(OUTPUTS, f"{job}.final.mp4")
    if os.path.exists(single):
        return [single]
    prefix = f"{job}__"
    if not os.path.isdir(OUTPUTS):
        return []
    return sorted(
        os.path.join(OUTPUTS, f)
        for f in os.listdir(OUTPUTS)
        if f.startswith(prefix) and f.endswith(".final.mp4")
    )


def clip_info(sub, path):
    """Per-clip facts the YouTube loader needs: what the clip says, how long it is, its shape."""
    info = {"text": "", "duration": None, "vertical": None}
    try:
        sys.path.insert(0, ROOT)
        import doctor
        meta = doctor.find_clip_metadata(sub) or {}
        info["text"] = (meta.get("text") or "")[:300]
        info["has_impact"] = bool(meta.get("has_impact"))
        info["engagement_score"] = meta.get("engagement_score")
    except Exception:
        pass
    try:
        import subprocess
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=width,height:format=duration", "-of", "json", path],
                             capture_output=True, text=True, timeout=30).stdout
        d = json.loads(out)
        st = d["streams"][0]
        info["duration"] = round(float(d["format"]["duration"]), 1)
        info["vertical"] = st["height"] >= st["width"]
    except Exception:
        pass
    return info


def main():
    p = argparse.ArgumentParser()
    p.add_argument("job")
    p.add_argument("--title", default=None)
    p.add_argument("--date", default=None)
    p.add_argument("--label", default=None, help="folder label, e.g. warzone: clips go to outputs/clips/<label>/<date>_<title>/")
    args = p.parse_args()

    files = find_outputs(args.job)
    if not files:
        print(json.dumps({"error": f"no finished outputs found for job {args.job}"}))
        sys.exit(1)

    day = args.date or date.today().isoformat()
    slug = slugify(args.title or args.job)
    base = os.path.join(OUTPUTS, "clips", slugify(args.label, 40)) if args.label else os.path.join(OUTPUTS, "clips")
    dest_dir = os.path.join(base, f"{day}_{slug}")
    os.makedirs(dest_dir, exist_ok=True)

    moved = []
    clips = []
    for i, f in enumerate(files, start=1):
        dest = os.path.join(dest_dir, f"{i:02d}.mp4")
        sub = os.path.basename(f)[: -len(".final.mp4")]
        clips.append(clip_info(sub, f))
        shutil.move(f, dest)
        moved.append(dest)

    manifest = {
        "job": args.job,
        "title": args.title,
        "date": day,
        "clip_count": len(moved),
        "label": args.label,
        "clips": clips,
    }
    with open(os.path.join(dest_dir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)

    print(json.dumps({"dest_dir": dest_dir, "files": moved}))


if __name__ == "__main__":
    main()
