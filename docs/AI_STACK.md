# AI stack map

One row per pipeline stage: the tool in use, its license, and any opt-in replacement under `lib/ai_stack/`.
Model pins live in `lib/models.py`. Every opt-in adapter is off by default, selected by an env var, and falls
back to the current tool on any failure. Nothing here turns on paid usage.

| Stage | Current tool | License | Opt-in replacement | Switch |
|---|---|---|---|---|
| Transcription | faster-whisper | MIT | Watch: Cohere Transcribe 2 (see radar) | — |
| Moment scoring and metadata | Claude | API (paid per token) | — | — |
| Vertical reframe and render | ffmpeg + OpenCV face tracking | LGPL/GPL ffmpeg build, Apache-2.0 OpenCV | — | — |
| Captions, thumbnails, B-roll | Muapi (Open Generative AI backend) | per-provider | — | — |
| Voiceover (Motion Studio) | Kokoro ONNX (`studio/motion/voice.py`) | Apache-2.0 | — | — |
| **Dubbing / voice cloning** | VoiceStudio (local) | **default weights non-commercial** | **Qwen3-TTS 0.6B Base** (`lib/ai_stack/dubbing.py`) | `DUB_ENGINE=qwen3` |
| Client inbox | Chatwoot | MIT (self-hosted) | — | — |
| Posting | Metricool + built-in publishers | SaaS / own code | — | — |
| SEO | OpenSEO | per repo | — | — |

## Dubbing: `lib/ai_stack/dubbing.py`

- `DUB_ENGINE` — `voicestudio` (default, unchanged behavior) or `qwen3`.
- `DUB_QWEN3_MODEL` — override the pinned model (a local snapshot path for offline machines, or `Qwen/Qwen3-TTS-12Hz-1.7B-Base` for higher quality on a GPU).
- `DUB_DEVICE` — `auto` (CUDA, then Apple MPS, then CPU), or force one.
- `DUB_REQUIRE_COMMERCIAL=1` — logs a warning whenever a non-commercial engine is selected.
- Install on the machine that dubs: `pip install qwen-tts==0.1.1` (pins transformers 4.57.3 and accelerate 1.12.0; use a separate venv if the pipeline venv pins other versions). First run downloads about 2.5 GB of weights from Hugging Face.
- Languages: en, zh, ja, ko, de, fr, ru, pt, es, it. Anything else returns None and the caller keeps VoiceStudio.
- Pass the source segment's transcript as `ref_text` (we already have it from faster-whisper) for in-context cloning; without it the adapter uses speaker-embedding-only cloning.
- Cost per clip: $0 in API fees; local compute only. VoiceStudio is also $0 but cannot be sold under its default weights.
