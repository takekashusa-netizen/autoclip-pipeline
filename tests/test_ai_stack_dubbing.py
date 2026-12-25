"""Dubbing adapter: off by default, falls back on failure, maps languages, never uses paid or remote APIs."""
import sys, types
import numpy as np
import pytest

from lib.ai_stack import dubbing


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    dubbing._MODEL = None
    for k in ("DUB_ENGINE", "DUB_REQUIRE_COMMERCIAL", "DUB_DEVICE"):
        monkeypatch.delenv(k, raising=False)
    yield
    dubbing._MODEL = None


def test_default_is_current_tool(tmp_path):
    assert dubbing.engine() == "voicestudio"
    assert dubbing.synthesize("hi", "ref.wav", "es", str(tmp_path / "o.wav")) is None


def test_qwen3_missing_package_falls_back(monkeypatch, tmp_path):
    monkeypatch.setenv("DUB_ENGINE", "qwen3")
    monkeypatch.setitem(sys.modules, "qwen_tts", None)  # import fails
    assert dubbing.synthesize("hola", "ref.wav", "es", str(tmp_path / "o.wav")) is None


def test_qwen3_unsupported_language_falls_back(monkeypatch, tmp_path):
    monkeypatch.setenv("DUB_ENGINE", "qwen3")
    assert dubbing.synthesize("namaste", "ref.wav", "hi", str(tmp_path / "o.wav")) is None


def test_qwen3_happy_path_with_stub(monkeypatch, tmp_path):
    calls = {}

    class Stub:
        def generate_voice_clone(self, **kw):
            calls.update(kw)
            return [np.zeros(2400, dtype=np.float32)], 24000

    dubbing._MODEL = Stub()
    monkeypatch.setenv("DUB_ENGINE", "qwen3")
    out = dubbing.synthesize("hola", "ref.wav", "es-MX", str(tmp_path / "o.wav"), ref_text="hey")
    assert out and (tmp_path / "o.wav").exists()
    assert calls["language"] == "Spanish" and calls["ref_text"] == "hey"

    calls.clear()
    dubbing.synthesize("hola", "ref.wav", "es", str(tmp_path / "p.wav"))
    assert calls.get("x_vector_only_mode") is True and "ref_text" not in calls


def test_pins_flag_licenses():
    from lib.models import is_commercial
    assert is_commercial("dub_qwen3") and not is_commercial("dub_voicestudio")
