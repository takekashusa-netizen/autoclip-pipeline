#!/usr/bin/env bash
# clip-stage: uploads each clip the takekash.com post queue asks for, about 14 hours before it posts (Instagram and Facebook fetch it from there).
# Safe to re-run: skips clips that are already up. Runs hourly. Log: ~/autoclip-pipeline/logs/clip_stage.log
ROOT="${STAGE_ROOT:-$HOME/autoclip-pipeline}"; CURL="${STAGE_CURL:-curl}"; NOW="${STAGE_NOW:-$(date +%s)}"; SITE="https://takekash.com"
log() { LAST="$*"; echo "[$(date '+%Y-%m-%d %H:%M:%S')] clip-stage: $*"; }
TOKEN="${CLIP_UPLOAD_TOKEN:-}"
if [ -z "$TOKEN" ] && [ -f "$ROOT/.clip_token" ]; then TOKEN=$(tr -d ' \r\n' < "$ROOT/.clip_token"); fi
if [ -z "$TOKEN" ] && [ -f "$HOME/.takekash/clip_token" ]; then TOKEN=$(tr -d ' \r\n' < "$HOME/.takekash/clip_token"); fi
if [ -z "$TOKEN" ]; then
  for f in "$HOME/.zshrc" "$HOME/.zprofile" "$HOME/.bash_profile" "$ROOT/.env"; do
    [ -f "$f" ] || continue
    t=$(grep -E '^(export )?CLIP_UPLOAD_TOKEN=' "$f" | tail -1 | sed -E 's/^(export )?CLIP_UPLOAD_TOKEN=//; s/^["'"'"']//; s/["'"'"']$//')
    if [ -n "$t" ]; then TOKEN="$t"; break; fi
  done
fi
if [ -z "$TOKEN" ]; then log "no upload token found. Copy CLIP_UPLOAD_TOKEN from Railway (site > Variables) into the file ~/.takekash/clip_token"; exit 0; fi
# The site's post queue says which videos it needs (next 14 hours, plus ones just sent). Moved or re-spread posts follow along.
if ! NEEDED=$($CURL -sS -f --max-time 30 -H "Authorization: Bearer $TOKEN" "$SITE/api/clips-needed" 2>/dev/null); then
  log "could not get the upload list from the site; will retry next hour"; exit 0
fi
NEEDED=$(printf '%s\n' "$NEEDED" | grep -E '^[A-Za-z0-9][A-Za-z0-9._-]{0,119}\.mp4$')
# relay housekeeping: this Mac is the library, the site only borrows clips. Remove clips from the site that are not needed
# AND are safely kept here (same name and size), so the site's small disk never fills up.
LISTING=$($CURL -sS -f --max-time 30 -H "Authorization: Bearer $TOKEN" "$SITE/clips/" 2>/dev/null || true)
tot=0; cnt=0; freed=0
for pair in $(echo "$LISTING" | grep -o '"name":"[^"]*","size":[0-9]*' | sed -E 's/"name":"([^"]*)","size":([0-9]*)/\1|\2/'); do
  n="${pair%%|*}"; sz="${pair##*|}"; cnt=$((cnt+1)); tot=$((tot+sz))
  printf '%s\n' "$NEEDED" | grep -qxF "$n" && continue
  mac=$(find "$ROOT/outputs" -maxdepth 3 -name "$n" -size "${sz}c" 2>/dev/null | head -1)
  if [ -n "$mac" ] && $CURL -sS -f -X DELETE -H "Authorization: Bearer $TOKEN" "$SITE/clips/$n" -o /dev/null; then freed=$((freed+sz)); log "freed $n from the site (kept on this Mac)"; fi
done
log "site clip storage: $cnt files, $((tot/1048576)) MB before cleanup, $((freed/1048576)) MB freed"
up=0; have=0; miss=0
for name in $NEEDED; do
  code=$($CURL -s -o /dev/null -w '%{http_code}' -I "$SITE/clips/$name" || echo 000)
  if [ "$code" = "200" ]; then have=$((have+1)); continue; fi
  src=$(find "$ROOT/outputs" -maxdepth 3 -type f -name "$name" 2>/dev/null | head -1)
  if [ -z "$src" ]; then log "missing on this Mac: $name"; miss=$((miss+1)); continue; fi
  if $CURL -sS -f --max-time 1500 -T "$src" -H "Authorization: Bearer $TOKEN" "$SITE/clips/$name" -o /dev/null; then log "uploaded $name"; up=$((up+1)); else log "upload failed: $name (will retry next hour)"; fi
done
log "done: $up uploaded, $have already up, $miss missing"
# kashbots-report: tell the Admin Hub this run finished (never blocks or fails the run)
[ -x "$HOME/autoclip-pipeline/lib/kashbot.sh" ] && "$HOME/autoclip-pipeline/lib/kashbot.sh" "Clip Uploader" "" idle "${LAST:-run finished}" "run finished" >/dev/null 2>&1 || true
