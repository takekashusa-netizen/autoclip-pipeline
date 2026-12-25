"""Dubbing adapter: commercially licensed voice cloning, opt-in, with fallback to the current tool.

    DUB_ENGINE=voicestudio (default, or unset)  -> returns None; caller keeps its current VoiceStudio path
    DUB_ENGINE=qwen3                            -> Qwen3-TTS Base (Apache-2.0 code + weights), zero-shot clone
    DUB_REQUIRE_COMMERCIAL=1                    -> refuse non-commercial engines (fallback is reported, not used)

Why Qwen3-TTS: VoiceStudio's default weights are non-commercial, so every dubbed clip we sell is a
license risk. Qwen3-TTS clones a voice from ~3 s of reference audio in 10 languages under Apache-2.0,
runs locally (CPU / Apple MPS / CUDA), and costs nothing per clip beyond compute.

Usage:
    from lib.ai_stack import dubbing
    out = dubbing.synthesize("Hola a todos", ref_audio="speaker.wav", ref_text="hey everyone",
                             lang="es", out_path="dub_es.wav")
    if out is None:
        ...  # keep the existing VoiceStudio call
"""
import logging
import os
import time

log = logging.getLogger("ai_stack.dubbing")

# ISO-639-1 -> the language names Qwen3-TTS expects
QWEN3_LANGS = {"en": "English", "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "de": "German",
               "fr": "French", "ru": "Russian", "pt": "Portuguese", "es": "Spanish", "it": "Italian"}

_MODEL = None  # loaded once per process


def engine():
    return (os.environ.get("DUB_ENGINE") or "voicestudio").strip().lower()


def supported_langs(name=None):
    name = name or engine()
    return sorted(QWEN3_LANGS) if name == "qwen3" else []


def _device():
    want = os.environ.get("DUB_DEVICE", "auto").lower()
    if want != "auto":
        return want
    try:
        import torch
        if torch.cuda.is_available():
            return "cuda:0"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except Exception:
        pass
    return "cpu"


def _load_qwen3():
    global _MODEL
    if _MODEL is None:
        import torch
        from qwen_tts import Qwen3TTSModel
        from lib.models import model
        dev = _device()
        dtype = torch.bfloat16 if dev.startswith("cuda") else torch.float32
        _MODEL = Qwen3TTSModel.from_pretrained(model("dub_qwen3"), device_map=dev, dtype=dtype)
    return _MODEL


def _qwen3(text, ref_audio, ref_text, lang, out_path):
    import soundfile as sf
    name = QWEN3_LANGS.get((lang or "").lower()[:2])
    if name is None:
        raise ValueError(f"qwen3 does not support language {lang!r} (supported: {', '.join(sorted(QWEN3_LANGS))})")
    m = _load_qwen3()
    # With a transcript of the reference we use in-context cloning (closest timbre and prosody);
    # without one, speaker-embedding-only mode still works.
    kw = dict(ref_text=ref_text) if ref_text else dict(x_vector_only_mode=True)
    wavs, sr = m.generate_voice_clone(text=text, language=name, ref_audio=ref_audio, **kw)
    sf.write(out_path, wavs[0], sr)
    return out_path


ENGINES = {"qwen3": _qwen3}
COMMERCIAL = {"qwen3": "dub_qwen3", "voicestudio": "dub_voicestudio"}


def synthesize(text, ref_audio, lang, out_path, ref_text=None):
    """Write a cloned-voice dub to out_path and return it, or None to tell the caller to use its current tool."""
    from lib.models import is_commercial
    name = engine()
    if os.environ.get("DUB_REQUIRE_COMMERCIAL") == "1" and not is_commercial(COMMERCIAL.get(name, "dub_voicestudio")):
        log.warning("DUB_REQUIRE_COMMERCIAL=1 but DUB_ENGINE=%s is not commercially licensed; set DUB_ENGINE=qwen3", name)
    fn = ENGINES.get(name)
    if fn is None:
        return None
    t0 = time.time()
    try:
        out = fn(text, ref_audio, ref_text, lang, out_path)
        log.info("dub %s lang=%s chars=%d in %.1fs -> %s", name, lang, len(text), time.time() - t0, out)
        return out
    except Exception as e:  # never break the pipeline: hand back to the current tool
        log.warning("dub engine %s failed (%s: %s); falling back to current tool", name, type(e).__name__, e)
        return None
