#!/usr/bin/env bash
# get_vod.sh <vod-url> <job-name>  -> downloads the VOD to projects/<job>/raw/source.mp4 (nothing is cut, uploaded or posted)
# Example: bash ~/autoclip-pipeline/get_vod.sh "https://www.twitch.tv/videos/2961290490" nba2k_raquan
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$ROOT/venv_pipeline/bin:$PATH"; cd "$ROOT"; mkdir -p logs
url="${1:-}"; job="${2:-}"
[[ "$url" =~ twitch\.tv/videos/[0-9]+ && "$job" =~ ^[a-z0-9_]+$ ]] || { echo 'usage: bash get_vod.sh "<twitch vod url>" <job_name_lowercase>'; exit 2; }
kb() { [[ -f "$ROOT/lib/kashbot.sh" ]] && bash "$ROOT/lib/kashbot.sh" "Clip Cutter" "" "$1" "$2" "$3" >/dev/null 2>&1 || true; }
echo "[$(date '+%H:%M:%S')] downloading $url as $job (this can take a while; the Mac stays awake)"; kb working "Downloading ${job}" "download started"
res="$(nice -n 10 caffeinate -dis python3 "$ROOT/lib/fetch_url.py" "$job" "$url" 2>&1 | tee -a "logs/get_${job}.log" | tail -1)"
err="$(python3 -c "import json,sys; print(json.loads(sys.argv[1]).get('error',''))" "$res" 2>/dev/null || echo "unreadable fetch result")"
if [[ -n "$err" ]]; then echo "download failed: $err"; kb blocked "Download of ${job} failed" "$err"; exit 1; fi
ls -la "projects/$job/raw/" 2>/dev/null; echo "done: projects/$job/raw/source.mp4"; kb idle "Downloaded ${job}" "source ready"
