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
