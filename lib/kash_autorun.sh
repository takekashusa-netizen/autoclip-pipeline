#!/usr/bin/env bash
# kash_autorun.sh -- runs on a timer. Finishes bleeping, builds reel + thumbnails + vertical copies, CHECKS the result, and only then
# uploads the reel to YouTube (private, with thumbnail). Owner standing rule 2026-12-20: finished and checked work goes out automatically.
# Safe to re-run: every stage skips what's done. A failed check stops posting and writes the reason to logs/autorun_status.txt.
# DRY=1 runs the checks only.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; cd "$ROOT" || exit 1; mkdir -p logs
LOCK="$ROOT/logs/autorun.run.lock"
if [ -z "${DRY:-}" ]; then
  [ -d "$LOCK" ] && [ -n "$(find "$LOCK" -mmin -120 2>/dev/null)" ] && exit 0
  rm -rf "$LOCK" 2>/dev/null; mkdir -p "$LOCK" 2>/dev/null; trap 'rm -rf "$LOCK" 2>/dev/null' EXIT
fi
source venv_pipeline/bin/activate 2>/dev/null
ST="$ROOT/logs/autorun_status.txt"; say(){ echo "[$(date '+%F %T')] $*" | tee -a "$ST"; }
EV="${EVENTS_DIR:-projects/nba2k_raquan/events_g1}"; NAME="${REEL_NAME:-GtaxZombies_Raquan_G1_Highlights}"
H="$EV/highlights"; R="$EV/reel/$NAME.mp4"; T="$EV/reel/$NAME.thumb.jpg"; DONE="$EV/reel/$NAME.posted"
[ -f "$DONE" ] && exit 0
n=$(ls "$H"/*.mp4 2>/dev/null | grep -vc '\.bleeped\.mp4$'); [ "$n" -gt 0 ] || exit 0
b=$(ls "$H"/*.bleeped.json 2>/dev/null | wc -l)
if [ "$b" -lt "$n" ] && [ -z "${DRY:-}" ]; then say "bleeping $((n-b)) clips"; nice -n 15 bash lib/bleep_all.sh "$H" --board all >> logs/autorun_bleep.log 2>&1; b=$(ls "$H"/*.bleeped.json | wc -l); fi
[ "$b" -ge "$n" ] || { say "WAIT: only $b of $n clips bleeped"; exit 0; }
[ -f "$H/bleep_errors.txt" ] && { say "STOP: bleep errors in $H/bleep_errors.txt"; exit 0; }
if [ ! -f "$R" ] && [ -z "${DRY:-}" ]; then say "building reel"; nice -n 15 python3 lib/make_reel.py "$H" "$R" --require-bleeped >> logs/autorun.log 2>&1; fi
if [ ! -f "$T" ] && [ -f "$R" ] && [ -z "${DRY:-}" ]; then
  nice -n 15 python3 lib/make_thumbs.py "$H/$(ls "$H" | grep -m1 'ast-pts-reb.*mp4$' | grep -v bleeped)" --reel "$T" --text "18 PTS|20 REB|7 BLK" --sub "FULL GAME HIGHLIGHTS" --at 10 >> logs/autorun.log 2>&1; fi
# ---- checks: must all pass before anything is posted
fail=""
[ -f "$R" ] || fail="$fail reel-missing"
if [ -f "$R" ]; then
  dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$R" 2>/dev/null | cut -d. -f1); [ "${dur:-0}" -ge 120 ] || fail="$fail reel-too-short(${dur:-0}s)"
  ffprobe -v error -select_streams a -show_entries stream=codec_name -of csv=p=0 "$R" | grep -q . || fail="$fail reel-no-audio"
  [ "$(wc -c < "$R")" -lt 8000000000 ] || fail="$fail reel-too-big"
fi
[ -f "$T" ] && [ "$(wc -c < "$T")" -lt 2000000 ] || fail="$fail thumbnail-missing-or->2MB"
[ -z "$fail" ] || { say "CHECK FAILED:$fail -- not posting"; exit 0; }
say "checks passed (reel ${dur}s, $n clips bleeped)"
[ -n "${DRY:-}" ] && { say "DRY run: would upload now"; exit 0; }
if bash post_g1_reel.sh >> logs/autorun_post.log 2>&1; then date > "$DONE"; say "UPLOADED reel to YouTube (private) with thumbnail"; else say "UPLOAD FAILED -- see logs/autorun_post.log (will retry next run)"; fi
