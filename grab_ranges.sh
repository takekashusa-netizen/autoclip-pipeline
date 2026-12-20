#!/usr/bin/env bash
# grab_ranges.sh <twitch vod url> <job_name> "<start>-<end>" ["<start>-<end>" ...]   (times as h:mm:ss or seconds)
# Step 2: downloads ONLY those minutes in full quality (up to 1080p) into projects/<job>/highlights/NN_<start>.mp4. Nothing is uploaded or posted.
# Example: bash grab_ranges.sh "https://www.twitch.tv/videos/123" nba2k_raquan "0:41:10-0:41:55" "1:12:30-1:13:15"
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; export PATH="$ROOT/venv_pipeline/bin:$PATH"; cd "$ROOT"; mkdir -p logs
url="${1:-}"; job="${2:-}"; shift 2 2>/dev/null || true
[[ "$url" =~ twitch\.tv/videos/[0-9]+ && "$job" =~ ^[a-z0-9_]+$ && $# -ge 1 ]] || { echo 'usage: bash grab_ranges.sh "<vod url>" <job_name> "0:41:10-0:41:55" ["..."]'; exit 2; }
kb() { [[ -f "$ROOT/lib/kashbot.sh" ]] && bash "$ROOT/lib/kashbot.sh" "Clip Cutter" "" "$1" "$2" "$3" >/dev/null 2>&1 || true; }
D="projects/$job/highlights"; mkdir -p "$D"; n=0; bad=0
for r in "$@"; do
  [[ "$r" =~ ^[0-9:]+-[0-9:]+$ ]] || { echo "skipping '$r' (use start-end like 0:41:10-0:41:55)"; bad=$((bad+1)); continue; }
  n=$((n+1)); s="${r%-*}"; tag="$(printf %02d $n)_${s//:/-}"
  echo "[$(date '+%H:%M:%S')] range $n: $r"; kb working "Grabbing highlights for ${job}" "range $r"
  if ! nice -n 10 caffeinate -dis python3 -m yt_dlp -N 8 -f "bv*[height<=1080]+ba/b[height<=1080]/b" --download-sections "*${r}" --force-keyframes-at-cuts --merge-output-format mp4 -o "$D/${tag}.%(ext)s" "$url" >> "logs/grab_${job}.log" 2>&1; then
    echo "range $r failed, see logs/grab_${job}.log"; bad=$((bad+1)); fi
done
ls -la "$D"; kb idle "Highlights for ${job} ready" "$((n-bad)) of $n ranges"; echo "done: $D"
