"""Scheduled auto-posting: queue each finished clip to every platform at the
next open research-backed slot (lib/publish_scheduler.py does slots, retries
and the actual posting; Metricool/YouTube/TikTok/IG publishers stay as-is)."""
import os
import sys

from .common import ROOT, clip_stem

sys.path.insert(0, os.path.join(ROOT, "lib"))

PLATFORMS = ["tiktok", "youtube", "instagram"]
ALL_PLATFORMS = ["tiktok", "youtube", "instagram", "facebook", "linkedin", "x"]


def queue_everywhere(client, video_url, title, description="", tags=None, day=None, dry_run=False):
    """Client clips: one Metricool post per linked platform, own SEO text and best hour each
    (lib/metricool_publish.py). The client's linked networks come from ~/.takekash/clients.json."""
    import metricool_publish
    return metricool_publish.post(client, video_url, title, description, tags, day, dry_run)


def queue(clip, titles, platforms=None, description="", tags=None, content_type="gaming", dry_run=False):
    platforms = platforms or PLATFORMS
    out = []
    for i, p in enumerate(platforms):
        title = titles[i % len(titles)] if titles else clip_stem(clip)
        item = {"platform": p, "content_id": f"{clip_stem(clip)}_{p}", "video_path": os.path.abspath(clip),
                "title": title}
        if not dry_run:
            import publish_scheduler
            res = publish_scheduler.enqueue(p, item["content_id"], item["video_path"], title, description,
                                            tags or [], content_type)
            item["scheduled"] = res
        out.append(item)
    return out
