# Ledger entry (to append to docs/PIPELINE_LEDGER.md; the big ledgers exceed the connector upload size)

## 2026-12-24 — Decision: commercially licensed dubbing engine (weekly AI tool scout)

- **Problem:** VoiceStudio's default weights are non-commercial, so dubbed clips sold to customers carry license risk.
- **Decision:** Add Qwen3-TTS 0.6B Base (Apache-2.0 code and weights) as an opt-in dubbing engine in `lib/ai_stack/dubbing.py`, selected with `DUB_ENGINE=qwen3`, falling back to VoiceStudio on any failure or unsupported language. Default behavior unchanged. No paid usage.
- **Why this one:** mature (open-sourced Jan 2026, pip package, MLX/Apple Silicon ports), zero-shot cloning from ~3 s of audio, 10 languages, runs on CPU/MPS/CUDA, $0 per clip.
- **Runner-up:** ZONOS3-Mini (Apache-2.0, 43 languages, ~100M active params, Nov 2026); trial once its architecture ships in a tagged transformers release instead of git main.
- **Rejected:** Chatterbox (MIT but retired by its maker, Aug 2026, no updates); XTTS-v2, F5-TTS, Voxtral TTS, Fish Audio S2 Pro (non-commercial weights); ZONOS3-Small (needs an 80 GB H100).
- **Open:** owner to run one A/B dub on the Mac and pick the default.
