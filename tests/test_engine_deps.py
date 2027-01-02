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
