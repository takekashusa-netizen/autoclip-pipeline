"""Talker framing wired into extract_best_windows for vertical windows.

No ffmpeg needed: encode commands are captured by a fake runner, and the tracker is
replaced with a stub where needed.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "skills", "clip-select"))
sys.path.insert(0, ROOT)
import extract_best_windows as eb  # noqa: E402
import export_formats  # noqa: E402

STATIC = ("[0:v]crop='min(iw,ih*1080/1920)':'min(ih,iw*1920/1080)',"
          "scale=1080:1920[base]")
TALKER = "sendcmd=f=/tmp/framing.cmd,crop@gz=720:1280:0:0"


def _has_sendcmd(cmd):
    return any("sendcmd" in str(x) for x in cmd)


def test_static_vertical_filter_is_unchanged():
    assert eb._build_extract_filter(True, False) == STATIC + ";[base]null[outv]"


def test_talker_filter_replaces_the_static_crop():
    out = eb._build_extract_filter(True, False, TALKER)
    assert f"[0:v]{TALKER},scale=1080:1920[base]" in out
    assert "crop='min(iw" not in out


def test_horizontal_windows_ignore_the_talker_filter():
    assert eb._build_extract_filter(False, False, TALKER) == "[0:v]null[base];[base]null[outv]"


def test_static_flag_skips_tracking(monkeypatch):
    def tracker_must_not_run(*a, **k):
        raise AssertionError("tracker ran with talker_on=False")
    monkeypatch.setattr(export_formats, "talker_crop", tracker_must_not_run)
    calls = []
    eb._encode_window(calls.append, "src.mp4", {"start": 0, "end": 5}, 5, "out.mp4", True, False, "t")
    assert len(calls) == 1 and not _has_sendcmd(calls[0])


def test_tracking_error_falls_back_to_static_crop(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no detector")
    monkeypatch.setattr(export_formats, "talker_crop", boom)
    calls = []
    eb._encode_window(calls.append, "src.mp4", {"start": 0, "end": 5}, 5, "out.mp4", True, True, "t")
    assert len(calls) == 1 and not _has_sendcmd(calls[0])


def test_no_face_found_uses_static_crop(monkeypatch):
    monkeypatch.setattr(export_formats, "talker_crop", lambda *a, **k: None)
    calls = []
    eb._encode_window(calls.append, "src.mp4", {"start": 0, "end": 5}, 5, "out.mp4", True, True, "t")
    assert len(calls) == 1 and not _has_sendcmd(calls[0])


def test_failed_talker_encode_is_retried_with_static_crop(monkeypatch):
    monkeypatch.setattr(export_formats, "talker_crop", lambda *a, **k: TALKER)
    calls = []

    def run(cmd):
        calls.append(cmd)
        if _has_sendcmd(cmd):
            raise RuntimeError("ffmpeg failed on sendcmd")

    eb._encode_window(run, "src.mp4", {"start": 0, "end": 5}, 5, "out.mp4", True, True, "t")
    assert len(calls) == 2
    assert _has_sendcmd(calls[0]) and not _has_sendcmd(calls[1])


def test_talker_encode_uses_talker_filter_and_log_args(monkeypatch):
    monkeypatch.setattr(export_formats, "talker_crop", lambda *a, **k: TALKER)
    calls = []
    eb._encode_window(calls.append, "src.mp4", {"start": 0, "end": 5}, 5, "out.mp4", True, True, "t",
                      log_args=("-loglevel", "error"))
    assert len(calls) == 1 and _has_sendcmd(calls[0])
    assert calls[0][-2:] == ["-loglevel", "error"]
    assert calls[0][calls[0].index("-ss") + 1] == "0"
