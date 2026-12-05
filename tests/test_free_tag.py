import shutil, subprocess, pytest
from worker import free_tag

def test_filter_graph_places_end_card_in_last_2_5s():
    g = free_tag.filter_graph(1080, 1920, 30.0)
    assert "gte(t,27.50)" in g and "overlay=x=W-w-" in g

@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_stamp_keeps_clip_playable(tmp_path):
    p = tmp_path / "c.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=540x960:rate=30:duration=3",
                    "-c:v", "libx264", str(p)], check=True)
    assert free_tag.stamp(p) is True and p.stat().st_size > 0

def test_stamp_never_breaks_delivery(tmp_path):
    bad = tmp_path / "not-a-video.mp4"; bad.write_text("x")
    assert free_tag.stamp(bad) is False and bad.read_text() == "x"
