#!/bin/bash
# Drip-feeds the Raquan G1 vertical clips to takekash.com/clips as site space frees up.
# Safe to re-run. Stops on a full site (507) and tries again next run.
#   bash lib/stage_raquan.sh            run once (up to 6 new clips)
#   bash lib/stage_raquan.sh install    run hourly via launchd
ROOT="${ROOT:-$HOME/autoclip-pipeline}"
DIR="$ROOT/projects/nba2k_raquan/events_g1/vertical"
# Prefer the smaller re-encodes (about half the size, same 1080x1920) so they fit the site volume
[ -d "$ROOT/projects/nba2k_raquan/events_g1/vertical_small" ] && DIR="$ROOT/projects/nba2k_raquan/events_g1/vertical_small"
LOG="$HOME/.takekash/stage_raquan.log"
mkdir -p "$HOME/.takekash"

if [ "$1" = "install" ]; then
  P="$HOME/Library/LaunchAgents/com.takekash.stageraquan.plist"
  cat > "$P" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.takekash.stageraquan</string>
<key>ProgramArguments</key><array><string>/bin/bash</string><string>$ROOT/lib/stage_raquan.sh</string></array>
<key>StartInterval</key><integer>3600</integer>
<key>RunAtLoad</key><true/>
<key>StandardOutPath</key><string>$LOG</string>
<key>StandardErrorPath</key><string>$LOG</string>
</dict></plist>
EOF
  launchctl unload "$P" 2>/dev/null; launchctl load "$P" && echo "installed: runs hourly, log $LOG"
  exit 0
fi

T=$(tr -d ' \r\n' < "$ROOT/.clip_token" 2>/dev/null)
[ -z "$T" ] && T=$(tr -d ' \r\n' < "$HOME/.takekash/clip_token" 2>/dev/null)
[ -z "$T" ] && { echo "$(date) no clip token found"; exit 1; }

k=0; left=0
for f in "$DIR"/*_9x16.mp4; do
  [ -f "$f" ] || continue
  b=$(basename "$f"); n="nba2k27_raquan_$b"
  c=$(curl -s -o /dev/null -w '%{http_code}' -I "https://takekash.com/clips/$n")
  [ "$c" = 200 ] && continue
  if [ "$k" -ge 6 ] || [ "$stop" = 1 ]; then left=$((left+1)); continue; fi
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 900 -T "$f" -H "Authorization: Bearer $T" "https://takekash.com/clips/$n")
  case "$code" in
    2*) echo "$(date '+%m-%d %H:%M') up $n"; k=$((k+1));;
    507) echo "$(date '+%m-%d %H:%M') site full, will retry next run"; stop=1; left=$((left+1));;
    *) echo "$(date '+%m-%d %H:%M') FAILED $n http $code"; stop=1; left=$((left+1));;
  esac
done
echo "$(date '+%m-%d %H:%M') done: $k uploaded, $left still waiting"
