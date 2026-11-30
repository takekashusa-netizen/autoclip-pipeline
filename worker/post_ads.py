#!/usr/bin/env python3
"""Post TakeKash's own campaign ads to YouTube from the owner's Mac (uses youtube_token.pickle).

  python3 worker/post_ads.py youtube [--campaign campaigns/launch_2026-11.json] [--only takekash-launch,kash-tour]
                                     [--public]          # without --public they upload as unlisted for a last look

- Downloads each ad from the site (media_base) into ~/.takekash/ads/ (cached)
- Every link goes to the website with a ?ref= tag, so the Command Center shows which platform sent each visitor.
  {LINK} is takekash.com once it serves the new site, else takekash.netlify.app (checked at run time).
- Records what was posted in ~/.takekash/ads_posted.json, so running it twice never double-posts.
"""
import argparse
import json
import os
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_VENV_PY = os.path.join(ROOT, ".venv", "bin", "python")
if os.path.exists(_VENV_PY) and os.path.realpath(sys.prefix) != os.path.realpath(os.path.join(ROOT, ".venv")):
    os.execv(_VENV_PY, [_VENV_PY] + sys.argv)            # always run inside the project's checked setup (setup_mac.sh)
sys.path.insert(0, os.path.join(ROOT, "lib"))
HOME = os.path.join(os.path.expanduser("~"), ".takekash")
POSTED = os.path.join(HOME, "ads_posted.json")


def _ctx():
    """python.org Mac Pythons ship without system root certificates: use certifi's bundle when present"""
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def preflight():
    missing = [f for f in ("youtube_token.pickle", "youtube_client_secret.json") if not os.path.exists(os.path.join(ROOT, f))]
    if "youtube_token.pickle" in missing:
        sys.exit("YouTube login not on this Mac: copy youtube_token.pickle and youtube_client_secret.json from the "
                 f"iMac's autoclip-pipeline folder into {ROOT} (AirDrop), or run this on the iMac.")


def site_link():
    try:
        with urllib.request.urlopen("https://takekash.com/", timeout=15, context=_ctx()) as r:
            if b"short, high-impact clips" in r.read(400000):
                return "https://takekash.com/"
    except Exception:
        pass
    return "https://takekash.netlify.app/"


def fill(text, link):
    return text.replace("{LINK}", link.rstrip("/") + "/").replace("//?ref", "/?ref")


def fetch(base, name):
    os.makedirs(os.path.join(HOME, "ads"), exist_ok=True)
    path = os.path.join(HOME, "ads", name)
    if not os.path.exists(path):
        import shutil
        with urllib.request.urlopen(base + name, timeout=120, context=_ctx()) as r, open(path + ".part", "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(path + ".part", path)
    return path


def youtube(camp, only, public):
    preflight()
    import youtube_publish
    posted = json.load(open(POSTED)) if os.path.exists(POSTED) else {}
    link = site_link(); print(f"links point to {link}")
    for ad in camp["ads"]:
        if (only and ad["id"] not in only) or "youtube" not in ad:
            continue
        key = f"youtube:{ad['id']}"
        if key in posted:
            print(f"{ad['id']}: already posted {posted[key]['url']}"); continue
        y = ad["youtube"]
        path = fetch(camp["media_base"], ad["file"])
        res = youtube_publish.upload_video(path, y["title"], fill(y["description"], link), y["tags"],
                                           privacy_status="public" if public else "unlisted")
        posted[key] = {"url": res["url"], "privacy": "public" if public else "unlisted", "link": link}
        os.makedirs(HOME, exist_ok=True); json.dump(posted, open(POSTED, "w"), indent=1)
        print(f"{ad['id']}: {res['url']} ({posted[key]['privacy']})")


def main(argv=None):
    p = argparse.ArgumentParser(); p.add_argument("platform", choices=["youtube"])
    p.add_argument("--campaign", default=os.path.join(ROOT, "campaigns", "launch_2026-11.json"))
    p.add_argument("--only"); p.add_argument("--public", action="store_true")
    a = p.parse_args(argv)
    camp = json.load(open(a.campaign))
    youtube(camp, set(a.only.split(",")) if a.only else None, a.public)


if __name__ == "__main__":
    main()
