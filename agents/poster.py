"""Poster: SEO pack + scheduled posting for rendered, owner-approved clips only.

Each clip gets a platform pack from lib/seo_popular.shorts_pack (title, description, 3-5 hashtags for
Shorts, #fyp + niche for TikTok, max 5 for Instagram, YouTube tags <= 500 chars), using the Scout's
topics as pinned topics. Default is a dry run that writes posts.json; --live hands each item to
lib/publish_scheduler.py (next open research-backed slot per platform, its retries and publishers)."""
import json
import os
import sys
import time

from studio import schedule
from studio.common import StudioError

from .board import ROOT, Board

sys.path.insert(0, os.path.join(ROOT, "lib"))
BRAND = "Clipped by TakeKash - long videos into short, high-impact clips: https://takekash.com"
PLATFORMS = ["youtube", "tiktok", "instagram"]
KEY = {"youtube": "shorts", "tiktok": "tiktok", "instagram": "instagram"}


def post(job, live=False, platforms=None):
    import seo_popular
    b = Board(job)
    ready = [c for c in b.data["clips"] if c["status"] in {"rendered", "posted"} and c.get("final")]
    if not ready:
        raise StudioError(f"{job}: no rendered clips (approve + render first)")
    topics = [t for t in b.data.get("brief", {}).get("topics", []) if t in seo_popular.BANK]
    subject = ", ".join(g["game"] for g in b.data.get("brief", {}).get("games", [])) or (topics[0] if topics else "Shorts")
    items = []
    for c in ready:
        hook = c.get("title") or c.get("hook") or c["id"]
        pack = seo_popular.shorts_pack(subject, hook, [c.get("hook") or ""], links=["https://takekash.com"],
                                       brand_line=BRAND, live=False, pinned=topics or None)
        for p in platforms or PLATFORMS:
            meta = pack.get(KEY[p]) or pack.get(p) or {}
            tags = meta.get("hashtags", []) + meta.get("tags", [])
            q = schedule.queue(c["final"], [meta.get("title", hook)], [p], meta.get("description", ""), tags,
                               dry_run=not live)
            items.append({"clip": c["id"], "platform": p, "title": meta.get("title", hook), "at": time.time(),
                          "archetype": c.get("archetype"), "prompt_version": (c.get("task") or {}).get("prompt_version"),
                          "judge": (c.get("judge") or {}).get("score"),
                          "hashtags": meta.get("hashtags", []), "scheduled": q[0].get("scheduled"), "live": live})
        if live:
            c["status"] = "posted"
    path = os.path.join(b.dir, "posts.json"); json.dump(items, open(path, "w"), indent=1, default=str)
    b.log("poster", f"{'queued' if live else 'dry run'}: {len(items)} posts across {len(ready)} clips")
    if live:
        b.set(status="posted")
    b.save()
    return {"posts": items, "file": path, "live": live}
