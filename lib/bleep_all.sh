#!/usr/bin/env bash
# bleep_all.sh FOLDER [bleep.py options]  -- bleeps every clip in FOLDER one clip per process, retries a clip that dies, skips finished clips. Safe to re-run.
cd "$(dirname "$0")/.." || exit 1
d="${1:?folder}"; shift
for f in "$d"/*.mp4; do
  case "$f" in *.bleeped.mp4) continue;; esac
  b="${f%.mp4}"
  if [ -f "$b.bleeped.json" ] && { [ -f "$b.bleeped.mp4" ] || ! grep -q '"word"' "$b.bleeped.json"; }; then echo "already done: $(basename "$f")"; continue; fi
  for try in 1 2 3; do
    python3 lib/bleep.py "$f" "$@" && break
    echo "!! $(basename "$f") died (try $try), retrying"; sleep 3
  done
  [ -f "$b.bleeped.json" ] || echo "$(basename "$f")" >> "$d/bleep_errors.txt"
done
echo "bleep_all finished: $(ls "$d"/*.bleeped.json 2>/dev/null | wc -l) clips checked"
