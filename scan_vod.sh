#!/usr/bin/env bash
# scan_vod.sh <twitch vod url> <job_name> [seconds between frames, default 60]
# Step 1 of every new VOD: downloads a small 360p copy, then builds contact sheets (one frame per minute, labeled with the time) into projects/<job>/scan/.
# Then pick the moments and run grab_ranges.sh to download ONLY those minutes in full quality. Nothing is cut, uploaded or posted.
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; export PATH="$ROOT/venv_pipeline/bin:$PATH"; cd "$ROOT"; mkdir -p logs
url="${1:-}"; job="${2:-}"; step="${3:-60}"
[[ "$url" =~ twitch\.tv/videos/[0-9]+ && "$job" =~ ^[a-z0-9_]+$ ]] || { echo 'usage: bash scan_vod.sh "<twitch vod url>" <job_name_lowercase> [seconds]'; exit 2; }
kb() { [[ -f "$ROOT/lib/kashbot.sh" ]] && bash "$ROOT/lib/kashbot.sh" "Dead Space Scout" "" "$1" "$2" "$3" >/dev/null 2>&1 || true; }
D="projects/$job/scan"; mkdir -p "$D"; LOG="logs/scan_${job}.log"
if [[ ! -s "$D/scan.mp4" ]]; then
  echo "[$(date '+%H:%M:%S')] downloading the small 360p copy"; kb working "Scanning ${job}: downloading small copy" "360p download"
  nice -n 10 caffeinate -dis python3 -m yt_dlp -N 8 -f "b[height<=360]/bv*[height<=360]+ba/worst" --merge-output-format mp4 -o "$D/scan.mp4" "$url" >> "$LOG" 2>&1 \
    || { echo "download failed, see $LOG"; kb blocked "Scan of ${job} failed" "download failed"; exit 1; }
fi
kb working "Scanning ${job}: building contact sheets" "one frame every ${step}s"
python3 "$ROOT/lib/scan_sheets.py" "$D/scan.mp4" "$D" "$step" | tee -a "$LOG"
kb idle "Scan of ${job} ready" "sheets in $D"; echo "done: look at $D/sheet_*.jpg (or tell Claude)"
