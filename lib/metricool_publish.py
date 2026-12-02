#!/usr/bin/env python3
"""Post one clip to every platform a creator has linked, through Metricool.

Why Metricool: one connect link per client brand (no passwords, no per-platform
app audits), and one API for TikTok, YouTube Shorts, Instagram Reels, Facebook
Reels, LinkedIn and X.

Each platform gets its OWN post: its own text from seo_finalize (platform
hashtag caps and length limits), its own best hour from presets/best_times.json,
and the right network block (REEL / short / TikTok privacy).

Needs (API is on Metricool's Advanced plan):
  METRICOOL_TOKEN     account API token (Settings > API)
  METRICOOL_USER_ID   numeric user id
Client brands live OUTSIDE the public repo, in ~/.takekash/clients.json:
  {"gtaxzombies": {"blogId": "7017326", "networks": ["tiktok","youtube","facebook","instagram"],
                   "timezone": "America/Chicago"}}
Media must be a public, non-expiring URL (prepare_instagram_hosting.py puts clips on takekash.com/clips).

CLI:
  metricool_publish.py post CLIENT VIDEO_URL --title T [--desc D] [--tags #a #b] [--day YYYY-MM-DD] [--dry-run]
  metricool_publish.py connect-link CLIENT      # link the client opens to connect their own accounts
"""
import argparse, datetime as dt, json, os, sys, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
API = "https://app.metricool.com/api"
CLIENTS = os.path.expanduser(os.environ.get("TAKEKASH_CLIENTS", "~/.takekash/clients.json"))
NET = {"x": "twitter"}  # our name -> Metricool provider name


def clients():
    try:
        with open(CLIENTS) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def best_times(path=os.path.join(ROOT, "presets", "best_times.json")):
    with open(path) as f:
        return json.load(f)


def slot(platform, day, taken, bt=None):
    """First best hour for this platform on `day` not already used by that platform."""
    bt = bt or best_times()
    for h in bt.get(platform, [12]):
        t = dt.datetime.combine(day, dt.time(h))
        if (platform, t) not in taken:
            taken.add((platform, t))
            return t
    t = dt.datetime.combine(day, dt.time(bt.get(platform, [12])[0])) + dt.timedelta(days=1)
    taken.add((platform, t))
    return t


def network_block(platform, title):
    if platform == "instagram":
        return {"instagramData": {"type": "REEL", "showReelOnFeed": True}}
    if platform == "facebook":
        return {"facebookData": {"type": "REEL", "title": title[:255]}}
    if platform == "youtube":
        return {"youtubeData": {"type": "short", "title": title[:100], "privacy": "public", "madeForKids": False,
                                "category": "GAMING"}}
    if platform == "tiktok":
        return {"tiktokData": {"privacyOption": "PUBLIC_TO_EVERYONE", "title": title[:90]}}
    if platform == "linkedin":
        return {"linkedinData": {"type": "post", "previewIncluded": True}}
    if platform == "x":
        return {"twitterData": {"tags": []}}
    return {}


def build_posts(video_url, title, description, tags, platforms, day, tz, bt=None):
    import seo_finalize
    taken, posts = set(), []
    for p in platforms:
        item = seo_finalize.finalize({"platform": p, "title": title, "description": description,
                                      "tags": list(tags or []), "seo_live": False})
        if p == "tiktok":
            text = (item["description"] + " " + " ".join(item["tags"])).strip()
        elif p == "youtube":
            text = item["description"]
        else:
            text = item["description"]
        when = slot(p, day, taken, bt)
        body = {"publicationDate": {"dateTime": when.strftime("%Y-%m-%dT%H:%M:%S"), "timezone": tz},
                "text": text.replace("\n", " ") if p == "tiktok" else text,  # TikTok API drops line breaks
                "providers": [{"network": NET.get(p, p)}],
                "media": [video_url], "saveExternalMediaFiles": True, "autoPublish": True, "draft": False}
        body.update(network_block(p, item["title"] or title))
        posts.append({"platform": p, "when": when.isoformat(), "body": body})
    return posts


def _call(method, path, params, body=None):
    token, uid = os.environ.get("METRICOOL_TOKEN"), os.environ.get("METRICOOL_USER_ID")
    if not token or not uid:
        raise SystemExit("Set METRICOOL_TOKEN and METRICOOL_USER_ID (Metricool Advanced plan > Settings > API).")
    q = "&".join(f"{k}={v}" for k, v in {**params, "userId": uid}.items())
    req = urllib.request.Request(f"{API}{path}?{q}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"X-Mc-Auth": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return {"error": e.code, "detail": e.read().decode()[:400]}


def post(client, video_url, title, description="", tags=None, day=None, dry_run=False):
    c = clients().get(client)
    if not c:
        raise SystemExit(f"No client '{client}' in {CLIENTS}. Add its Metricool blogId and linked networks.")
    if not video_url.startswith("https://"):
        raise SystemExit("Metricool needs a public https URL for the video (run prepare_instagram_hosting.py first).")
    day = day or (dt.date.today() + dt.timedelta(days=1))
    posts = build_posts(video_url, title, description, tags, c["networks"], day, c.get("timezone", "America/Chicago"))
    for p in posts:
        p["result"] = "dry-run" if dry_run else _call("POST", "/v2/scheduler/posts", {"blogId": c["blogId"]}, p["body"])
    return posts


def connect_link(client):
    c = clients().get(client)
    if not c:
        raise SystemExit(f"No client '{client}' in {CLIENTS}.")
    r = _call("POST", "/v2/settings/brands/connections/anonymous-link", {"blogId": c["blogId"]})
    if r.get("error"):
        print("API refused the link (needs Advanced plan, or this endpoint is limited to white-label accounts). "
              "Make it by hand: Metricool > brand > Connections > Share > Create link (valid 71 hours).")
    return r


def main(argv=None):
    a = argparse.ArgumentParser()
    s = a.add_subparsers(dest="cmd", required=True)
    p = s.add_parser("post"); p.add_argument("client"); p.add_argument("video_url"); p.add_argument("--title", required=True)
    p.add_argument("--desc", default=""); p.add_argument("--tags", nargs="*", default=[]); p.add_argument("--day")
    p.add_argument("--dry-run", action="store_true")
    l = s.add_parser("connect-link"); l.add_argument("client")
    o = a.parse_args(argv)
    if o.cmd == "post":
        day = dt.date.fromisoformat(o.day) if o.day else None
        print(json.dumps(post(o.client, o.video_url, o.title, o.desc, o.tags, day, o.dry_run), indent=2))
    else:
        print(json.dumps(connect_link(o.client), indent=2))


if __name__ == "__main__":
    main()
