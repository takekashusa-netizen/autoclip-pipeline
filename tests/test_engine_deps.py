"""The two things that silently broke every cloud clip job: browser sign-in on a machine with no browser, and an audio
library release that faster-whisper can't use."""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))


def test_download_starts_without_a_browser(monkeypatch, tmp_path):
    yt_dlp = pytest.importorskip("yt_dlp")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    import fetch_url
    assert fetch_url.cookie_opts("") == {}
    assert fetch_url.cookie_opts("chrome") == {}
    yt_dlp.YoutubeDL({"quiet": True, **fetch_url.cookie_opts("chrome")}).cookiejar


def test_transcriber_can_read_audio(tmp_path):
    audio = pytest.importorskip("faster_whisper.audio")
    wav = str(tmp_path / "a.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=1", "-ar", "16000", "-ac", "1", wav], check=True)
    assert len(audio.decode_audio(wav)) == 16000


def test_failure_reason_goes_to_the_owner_not_the_log(tmp_path, capsys):
    import json
    import types
    sys.path.insert(0, ROOT)
    from worker.actions_customer_job import why_failed
    os.makedirs(tmp_path / "j")
    (tmp_path / "j" / "job.json").write_text(json.dumps({"error": "a\n  ^^^^\ndownload failed: nope"}))
    assert why_failed(types.SimpleNamespace(PROJECTS=str(tmp_path)), "j") == "a | download failed: nope"
    assert capsys.readouterr().out == ""


def test_pipeline_picks_the_video_not_the_notes():
    job = "zz-pick-test"
    raw = os.path.join(ROOT, "projects", job, "raw")
    os.makedirs(raw, exist_ok=True)
    try:
        pick = lambda: subprocess.run(["bash", "-c", f"source lib/common.sh && job_raw_file {job}"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        for name in ("a.json", "source_url.json", "source.mp4.part"):
            open(os.path.join(raw, name), "w").write("x")
        assert pick() == ""
        open(os.path.join(raw, "talk.mov"), "w").write("x")
        assert pick().endswith("/talk.mov")
        open(os.path.join(raw, "source.mp4"), "w").write("x")
        assert pick().endswith("/source.mp4")
    finally:
        import shutil
        shutil.rmtree(os.path.join(ROOT, "projects", job))


def test_a_lock_the_pipeline_already_removed_is_fine(tmp_path):
    pytest.importorskip("fastapi")
    sys.path.insert(0, ROOT)
    from web.main import _unlock
    _unlock(str(tmp_path / "gone.lock"))


def test_clips_keep_the_source_clock_and_word_times():
    sh = open(os.path.join(ROOT, "clip_pipeline.sh")).read()
    assert "export PIPELINE_KEEP_TIMELINE=1" in sh
    assert "'words': [{'start': w['start']-start" in sh          # captions need per-word times in every clip
    assert "PIPELINE_KEEP_TIMELINE" in open(os.path.join(ROOT, "skills/rough-cut/cut_engine.py")).read()


def test_captions_burn_onto_a_clip(tmp_path):
    import json
    sys.path.insert(0, ROOT)
    from worker import customer_captions
    clip, script = str(tmp_path / "a.final.mp4"), str(tmp_path / "script.json")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=540x960:d=2", clip], check=True)
    before = os.path.getsize(clip)
    json.dump({"kept_segments": [{"start": 0, "end": 1}]}, open(script, "w"))
    assert customer_captions.burn(clip, script) is False          # no words: left alone
    json.dump({"kept_segments": [{"words": [{"start": 0.1, "end": 1.8, "word": " hello"}]}]}, open(script, "w"))
    assert customer_captions.burn(clip, script) is True and os.path.getsize(clip) > before


def test_a_quiet_video_still_gets_every_clip_asked_for(tmp_path):
    import json
    sel = os.path.join(ROOT, "skills", "clip-select", "clip_select.py")
    script, out, aud = (str(tmp_path / n) for n in ("s.json", "o.json", "a.json"))
    json.dump({"transients": []}, open(aud, "w"))
    def run(kept, dur, fill="1"):
        json.dump({"transcription_available": True, "source_duration_sec": dur, "kept_segments": kept}, open(script, "w"))
        env = {**os.environ, "CLIP_SELECT_FILL": fill, "CLIP_SELECT_MAX_SEC": "60"}
        r = subprocess.run([sys.executable, sel, script, "45", "3", out, "0", "", aud], capture_output=True, text=True, env=env)
        assert r.returncode == 0, r.stderr
        return json.load(open(out))["clips"]
    talk = [{"start": 600 + i * 5, "end": 604 + i * 5, "text": "so the next step is the form"} for i in range(9)]
    clips = run(talk, 1140)
    assert len(clips) == 3 and all(8 <= c["end"] - c["start"] <= 60 for c in clips)
    assert any(c["start"] < 645 and c["end"] > 600 for c in clips)                       # the talking part is in there
    assert all(a["end"] <= b["start"] for a, b in zip(clips, clips[1:]))
    assert len(run([], 1140)) == 3 and len(run([], 30)) == 1 and run([], 1140, fill="0") == []
