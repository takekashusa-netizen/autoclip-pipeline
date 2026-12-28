import json, os, subprocess, sys, tempfile, shutil
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))
from link_label import label_for


def test_labels():
    assert label_for("Warzone solo win 20 kills") == "warzone"
    assert label_for("Apex Legends ranked grind") == "apex"
    assert label_for("NBA 2K27 REC build") == "nba-2k"
    assert label_for("Modern Warfare 4 first look") == "mw4"
    assert label_for("Episode 12 interview with a founder") == "podcast"
    assert label_for("Just chatting") == "other"


def test_organize_with_label(tmp_path, monkeypatch):
    import importlib
    import organize_output as oo
    out = tmp_path / "outputs"; out.mkdir()
    (out / "jobx__clip01.final.mp4").write_bytes(b"a"); (out / "jobx__clip02.final.mp4").write_bytes(b"b")
    monkeypatch.setattr(oo, "OUTPUTS", str(out))
    monkeypatch.setattr(sys, "argv", ["x", "jobx", "--title", "Big Win", "--date", "2026-12-17", "--label", "Warzone"])
    oo.main()
    d = out / "clips" / "warzone" / "2026-12-17_big-win"
    assert (d / "01.mp4").exists() and (d / "02.mp4").exists()
    assert json.load(open(d / "manifest.json"))["label"] == "Warzone"


if __name__ == "__main__":  # runs without pytest: python3 tests/test_link_label.py
    import pathlib
    import types
    test_labels()
    d = pathlib.Path(tempfile.mkdtemp())
    mp = types.SimpleNamespace(setattr=lambda o, n, v: setattr(o, n, v))
    test_organize_with_label(d, mp)
    print("ok")
