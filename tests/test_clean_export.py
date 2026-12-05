import os, sys, pathlib, shutil, subprocess
import pytest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "lib"))
from clean_export import clean_for_api, BrandedClipError


def touch(p):
    p.write_bytes(b"x"); return str(p)


def test_final_swaps_to_clean_twin(tmp_path):
    final = touch(tmp_path / "job.final.mp4"); clean = touch(tmp_path / "job.clean.mp4")
    assert clean_for_api(final) == clean


def test_final_without_twin_is_already_clean(tmp_path):
    final = touch(tmp_path / "job.final.mp4")
    assert clean_for_api(final) == final


def test_branded_needs_clean_sibling(tmp_path):
    branded = touch(tmp_path / "c_9x16.branded.mp4")
    with pytest.raises(BrandedClipError):
        clean_for_api(branded)
    clean = touch(tmp_path / "c_9x16.mp4")
    assert clean_for_api(branded) == clean


def test_finalize_keeps_clean_twin_out_of_final_globs():
    s = (pathlib.Path(__file__).resolve().parents[1] / "skills" / "finalize.sh").read_text()
    assert '.clean.mp4"' in s and 'cp "$src" "$clean"' in s


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_brand_writes_logo_copy_and_keeps_clean(tmp_path):
    root = pathlib.Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    pytest.importorskip("cv2")
    import export_formats
    clean = tmp_path / "c_9x16.mp4"; logo = tmp_path / "logo.png"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=1080x1920:d=1",
                    "-pix_fmt", "yuv420p", str(clean)], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=400x200",
                    "-frames:v", "1", str(logo)], check=True)
    out = export_formats.brand(clean, logo)
    assert out.name == "c_9x16.branded.mp4" and out.stat().st_size > 0 and clean.exists()
    # logo sits top right: red there, black bottom left
    def px(x, y):
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(out), "-vf", f"crop=2:2:{x}:{y}", "-frames:v", "1",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        return tuple(raw)
    assert px(960, 110)[0] > 150
    assert px(60, 1800)[0] < 40
