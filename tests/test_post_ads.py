import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from worker import post_ads  # noqa: E402


def test_campaign_links_are_tagged_and_fit_platforms():
    camp = json.load(open(os.path.join(ROOT, "campaigns", "launch_2026-11.json")))
    for ad in camp["ads"]:
        y = ad["youtube"]
        d = post_ads.fill(y["description"], "https://takekash.com/")
        assert "https://takekash.com/?ref=yt" in d and "{LINK}" not in d and len(y["title"]) <= 100
        assert len(",".join(y["tags"])) <= 500
        if ad["aspect"] == "9:16":
            assert "#shorts" in y["title"] and "?ref=tt" in ad["tiktok"]["link"] and "?ref=ig" in ad["instagram"]["link"]
            assert len(ad["instagram"]["caption"].split("#")) - 1 <= 5            # Instagram: max 5 hashtags
        assert "opus" not in json.dumps(ad).lower()


def test_youtube_never_double_posts(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(post_ads, "POSTED", str(tmp_path / "p.json")); monkeypatch.setattr(post_ads, "HOME", str(tmp_path))
    monkeypatch.setattr(post_ads, "site_link", lambda: "https://takekash.netlify.app/")
    monkeypatch.setattr(post_ads, "fetch", lambda base, name: "/x/" + name)
    monkeypatch.setattr(post_ads, "preflight", lambda: None)
    import types
    fake = types.SimpleNamespace(upload_video=lambda path, t, d, tags, privacy_status: calls.append((t, d, privacy_status)) or {"url": "https://youtu.be/x%d" % len(calls)})
    monkeypatch.setitem(sys.modules, "youtube_publish", fake)
    camp = json.load(open(os.path.join(ROOT, "campaigns", "launch_2026-11.json")))
    post_ads.youtube(camp, {"takekash-launch"}, public=False)
    post_ads.youtube(camp, {"takekash-launch"}, public=True)
    assert len(calls) == 1 and calls[0][2] == "unlisted" and "takekash.netlify.app/?ref=yt" in calls[0][1]


def test_preflight_explains_missing_youtube_login(tmp_path, monkeypatch):
    import pytest
    monkeypatch.setattr(post_ads, "ROOT", str(tmp_path))
    with pytest.raises(SystemExit) as e:
        post_ads.preflight()
    assert "youtube_token.pickle" in str(e.value)
