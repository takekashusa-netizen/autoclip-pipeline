"""Run ledger for owner-streams: only new stream time is planned, failures are retried at most MAX_TRIES times."""
import importlib.util
import json
import os

_SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "worker", "owner_streams.py")
_spec = importlib.util.spec_from_file_location("owner_streams_under_test", _SRC)
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def test_merge_state_marks_done_and_counts_failures():
    st = {"done": ["a:0:3600"], "fails": {"b:0:3600": 2}}
    new, failed = m.merge_state(st, [
        {"key": "b:0:3600", "status": "ok"},
        {"key": "c:0:3600", "status": "skipped"},
        {"key": "d:0:3600", "status": "failed", "reason": "x"},
        {"job": "nokey", "status": "ok"}])
    assert new["done"] == ["a:0:3600", "b:0:3600", "c:0:3600"]
    assert new["fails"] == {"d:0:3600": 1}
    assert failed == [{"chunk": "d:0:3600", "job": None, "tries": 1, "reason": "x"}]


def test_plan_skips_done_and_given_up_chunks(monkeypatch, tmp_path):
    out = tmp_path / "gh_out.txt"
    out.write_text("")
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setenv("ONLY_VIDEOS", "")
    monkeypatch.setattr(m, "list_streams", lambda: [
        {"id": "v1", "title": "t", "duration": 3 * 3600, "src": "https://www.twitch.tv/videos/1"}])
    monkeypatch.setattr(m, "load_state", lambda: {"done": ["v1:0:3600"], "fails": {"v1:3600:7200": m.MAX_TRIES}})
    m.plan()
    txt = out.read_text()
    mat = json.loads(txt.split("matrix=")[1].split("\n")[0])["include"]
    assert [x["start"] for x in mat] == [7200]
    assert "count=1" in txt


def test_growing_stream_redoes_its_last_chunk():
    assert m.chunk_key("v", 3600, 5000) != m.chunk_key("v", 3600, 7200)
