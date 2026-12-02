import datetime as dt, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))
import metricool_publish as M

TAGS = ["#ApexLegends", "#Apex", "#Clutch", "#Gaming", "#Twitch", "#Streamer", "#Win"]
ALL = ["tiktok", "youtube", "instagram", "facebook", "linkedin", "x"]

def posts():
    return M.build_posts("https://takekash.com/clips/a.mp4", "Insane 1v3 clutch for the win",
                         "He was down to one plate and still took all three. #apex", TAGS, ALL,
                         dt.date(2026, 12, 4), "America/Chicago")

def test_one_post_per_platform_with_right_provider_and_block():
    ps = posts()
    assert [p["platform"] for p in ps] == ALL
    nets = [p["body"]["providers"][0]["network"] for p in ps]
    assert nets == ["tiktok", "youtube", "instagram", "facebook", "linkedin", "twitter"]
    b = {p["platform"]: p["body"] for p in ps}
    assert b["instagram"]["instagramData"]["type"] == "REEL"
    assert b["facebook"]["facebookData"]["type"] == "REEL"
    assert b["youtube"]["youtubeData"]["type"] == "short" and b["youtube"]["youtubeData"]["madeForKids"] is False
    assert all(p["body"]["media"] == ["https://takekash.com/clips/a.mp4"] for p in ps)

def test_platform_rules_applied():
    b = {p["platform"]: p["body"]["text"] for p in posts()}
    assert len(b["x"]) <= 280 and b["x"].count("#") == 2
    assert b["instagram"].count("#") <= 5
    assert "\n" not in b["tiktok"]

def test_best_hours_from_measured_data():
    bt = M.best_times()
    w = {p["platform"]: p["when"] for p in posts()}
    assert w["tiktok"].endswith(f"{bt['tiktok'][0]:02d}:00:00")
    assert w["youtube"].endswith(f"{bt['youtube'][0]:02d}:00:00")

def test_same_platform_twice_gets_next_slot():
    taken = set(); d = dt.date(2026, 12, 4)
    a, b = M.slot("tiktok", d, taken), M.slot("tiktok", d, taken)
    assert a != b

def test_refuses_non_public_url(tmp_path, monkeypatch):
    f = tmp_path / "c.json"; f.write_text(json.dumps({"c": {"blogId": "1", "networks": ["tiktok"]}}))
    monkeypatch.setattr(M, "CLIENTS", str(f))
    try:
        M.post("c", "/Users/me/clip.mp4", "t", dry_run=True); assert False
    except SystemExit as e:
        assert "public https" in str(e)
    out = M.post("c", "https://x.com/a.mp4", "t", dry_run=True)
    assert out[0]["result"] == "dry-run"
