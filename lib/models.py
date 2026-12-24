"""Model pins for the AI stack. One place to change a model; every adapter reads from here.

Each pin records the license so a non-commercial weight can never slip into a paid path unnoticed.
Override any pin with the env var named in its entry (for a local snapshot path or a newer revision).
"""
import os

PINS = {
    # Dubbing / voice cloning (lib/ai_stack/dubbing.py)
    "dub_qwen3": {
        "env": "DUB_QWEN3_MODEL",
        "default": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",   # Base = the voice-clone variant
        "license": "Apache-2.0",
        "commercial": True,
    },
    "dub_voicestudio": {
        "env": None,
        "default": "VoiceStudio default weights (local, outside this repo)",
        "license": "non-commercial (default weights)",
        "commercial": False,
    },
}


def model(key):
    """Resolved model id or local path for a pin."""
    p = PINS[key]
    return os.environ.get(p["env"], p["default"]) if p["env"] else p["default"]


def is_commercial(key):
    return bool(PINS[key]["commercial"])
