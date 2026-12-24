#!/usr/bin/env bash
# One A/B test of the commercial dubbing engine (Qwen3-TTS, Apache-2.0) on this Mac.
# Usage: ./safe_run.sh ./scripts/dub_test.sh [reference.wav|clip.mp4] [clips_dir]
# Writes outputs/dub_test/<lang>.wav plus timing.txt. Own venv (.venv-dub) so the pipeline venv is untouched.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=""; for p in python3.12 python3.11 python3.10; do command -v "$p" >/dev/null && { PY="$p"; break; }; done
[ -n "$PY" ] || { echo "Need Python 3.10-3.12: brew install python@3.11"; exit 1; }
[ -d .venv-dub ] || "$PY" -m venv .venv-dub
. .venv-dub/bin/activate
pip install -q --upgrade pip
pip install -q "qwen-tts==0.1.1" "numpy<2" soundfile
OUT=outputs/dub_test; mkdir -p "$OUT"
SRC="${1:-}"; CLIPS="${2:-/Volumes/Data/Users/Apple/autoclip-pipeline/outputs}"
if [ -z "$SRC" ]; then SRC=$(find "$CLIPS" -type f -name '*.mp4' -exec ls -t {} + 2>/dev/null | head -1); fi
[ -n "$SRC" ] || { echo "No reference found. Pass a .wav or .mp4: ./scripts/dub_test.sh path/to/clip.mp4"; exit 1; }
REF="$OUT/ref.wav"
ffmpeg -y -loglevel error -ss 2 -t 8 -i "$SRC" -vn -ac 1 -ar 24000 "$REF"
echo "reference: $SRC"
DUB_ENGINE=qwen3 python - "$REF" "$OUT" <<'PY'
import sys, time, soundfile as sf
sys.path.insert(0, ".")
from lib.ai_stack import dubbing
ref, out = sys.argv[1], sys.argv[2]
lines = {"es": "Esta jugada fue increíble, mira cómo gané la pelea final.",
         "pt": "Essa jogada foi insana, olha como eu venci a luta final.",
         "fr": "Cette action était incroyable, regarde comment j'ai gagné le dernier combat."}
log = []
for lang, text in lines.items():
    t = time.time(); p = dubbing.synthesize(text, ref, lang, f"{out}/{lang}.wav"); dt = time.time() - t
    if p:
        dur = sf.info(p).duration
        log.append(f"{lang}: {dt:.1f}s to make {dur:.1f}s of audio (x{dt/dur:.1f} real time)")
    else:
        log.append(f"{lang}: FAILED, fell back (see log above)")
    print(log[-1], flush=True)
open(f"{out}/timing.txt", "w").write("\n".join(log) + "\n")
PY
command -v open >/dev/null && open "$OUT" || true
