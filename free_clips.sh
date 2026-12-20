#!/usr/bin/env bash
# free_clips.sh <vod-url> <streamer-name>
# Cuts the 3 free clips for one streamer from one VOD and files them in outputs/clips/free-<name>/ (nothing is uploaded or posted).
# Run it like:  bash ~/autoclip-pipeline/free_clips.sh "https://www.twitch.tv/videos/123" "SomeStreamer"
# One at a time: if another free-clips run is going it says so and stops. Log: logs/free_<name>.log
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$ROOT/venv_pipeline/bin:$PATH"
cd "$ROOT"
url="${1:-}"; name="${2:-}"
[[ "$url" =~ ^https?:// && -n "$name" ]] || { echo 'usage: bash free_clips.sh "<vod url>" "<streamer name>"'; exit 2; }
slug="$(echo "$name" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9\n' '-' | sed 's/--*/-/g; s/^-//; s/-$//')"
[[ -n "$slug" ]] || { echo "streamer name needs letters or numbers"; exit 2; }
job="free_${slug}_$(echo -n "$url" | shasum | cut -c1-6)"
mkdir -p logs
LOCK="$ROOT/.free_clips.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  old="$(cat "$LOCK/pid" 2>/dev/null || true)"
  if [[ -n "$old" ]] && kill -0 "$old" 2>/dev/null; then echo "free_clips: another run is already going (pid $old). Wait for it to finish."; exit 1; fi
  rm -rf "$LOCK"; mkdir "$LOCK"
fi
echo $$ > "$LOCK/pid"; trap 'rm -rf "$LOCK"' EXIT
LOG="logs/free_${slug}.log"
say() { echo "[$(date '+%H:%M:%S')] free_clips: $*" | tee -a "$LOG"; }
kb() { [[ -x "$ROOT/lib/kashbot.sh" ]] && "$ROOT/lib/kashbot.sh" "Clip Cutter" "" "$1" "$2" "$3" >/dev/null 2>&1 || true; }

if [[ "$url" == *twitch.tv/videos/* && ! "$url" =~ twitch\.tv/videos/[0-9]+ ]]; then echo "That is not a real Twitch VOD link (it should end in numbers). Use the streamer's actual VOD link."; exit 2; fi
if [[ "${FREE_SKIP_CHECK:-0}" != "1" ]]; then
  python3 - "$url" <<'PY' || { echo "free_clips: could not open that link within 2 minutes. Check the link works in a browser, then try again."; exit 1; }
import subprocess, sys
try:
    r = subprocess.run([sys.executable, "-m", "yt_dlp", "--simulate", "-q", "--no-warnings", sys.argv[1]], timeout=120, capture_output=True)
    sys.exit(0 if r.returncode == 0 else 1)
except Exception:
    sys.exit(1)
PY
fi
say "fetching ${url} for ${name}"; kb working "Free clips for ${name}: downloading" "download started"
res="$(python3 "$ROOT/lib/fetch_url.py" "$job" "$url" 2>&1)"
err="$(python3 -c "import json,sys; print(json.loads(sys.argv[1]).get('error',''))" "$res" 2>/dev/null || echo "unreadable fetch result")"
if [[ -n "$err" ]]; then say "download failed: $err"; kb blocked "Free clips for ${name}: download failed" "$err"; exit 1; fi
title="$(python3 -c "import json,sys; print(json.loads(sys.argv[1]).get('title',''))" "$res" 2>/dev/null)"
say "cutting 3 clips (this takes a while)"; kb working "Free clips for ${name}: cutting" "cutting 3 clips"
if PIPELINE_WHISPER_MODEL=tiny nice -n 10 bash "$ROOT/clip_pipeline.sh" "$job" short-tiktok-raw --clip-length 45 --clip-count 3 \
     --content-type gaming --auto-approve --skip-music >> "$LOG" 2>&1; then
  if python3 "$ROOT/lib/organize_output.py" "$job" --title "${title:-$name}" --label "free-${slug}" >> "$LOG" 2>&1; then
    say "done: your 3 clips are in outputs/clips/free-${slug}/"; kb idle "Finished free clips for ${name}" "3 clips ready"
  else say "clips made but could not be filed; look for outputs/${job}__clip*.final.mp4"; kb blocked "Free clips for ${name}: filing failed" "see log"; exit 1; fi
else say "pipeline failed, see $LOG"; kb blocked "Free clips for ${name}: pipeline failed" "see log"; exit 1; fi
