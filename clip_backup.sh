#!/bin/bash
# clip-backup: nightly one-way copy of the clip library (outputs/) to a second place. It never deletes anything at the destination,
# so a clean-up or a mistake on the working copy cannot wipe the backup. Safe to re-run. Log: ~/autoclip-pipeline/logs/clip_backup.log
ROOT="${BACKUP_ROOT:-$HOME/autoclip-pipeline}"; SRC="$ROOT/outputs"
log() { LAST="$*"; echo "[$(date '+%Y-%m-%d %H:%M:%S')] clip-backup: $*"; }
[ -d "$SRC" ] || { log "no outputs folder at $SRC"; exit 0; }
TARGETS=("${BACKUP_LOCAL:-$HOME/autoclip-archive/clip-library-backup}")
# optional extra target (external drive, or a shared folder from another Mac): put its folder path on one line in ~/.takekash/backup_target
if [ -f "$HOME/.takekash/backup_target" ]; then t=$(head -1 "$HOME/.takekash/backup_target" | tr -d '\r'); [ -n "$t" ] && TARGETS+=("$t"); fi
need_kb=$(du -sk "$SRC" 2>/dev/null | awk '{print $1}')
for T in "${TARGETS[@]}"; do
  case "$T" in /Volumes/*) [ -d "$(echo "$T" | cut -d/ -f1-3)" ] || { log "skipped $T: drive not connected"; continue; } ;; esac
  mkdir -p "$T" 2>/dev/null || { log "skipped $T: cannot create it"; continue; }
  free_kb=$(df -k "$T" | tail -1 | awk '{print $4}')
  if [ -n "$free_kb" ] && [ "$free_kb" -lt $(( need_kb + ${BACKUP_MIN_SPARE_KB:-20971520} )) ]; then log "skipped $T: less than 20 GB spare after the copy"; continue; fi
  if rsync -a --exclude '_review/' --exclude '*.part' --exclude '*.ytdl' --exclude '.DS_Store' "$SRC/" "$T/outputs/" 2>>"$ROOT/logs/clip_backup.err"; then
    a=$(find "$SRC" -type f -name '*.mp4' ! -name '*.part' | wc -l | tr -d ' '); b=$(find "$T/outputs" -type f -name '*.mp4' | wc -l | tr -d ' ')
    log "copied to $T: $a clips here, $b clips in the backup"
  else log "copy to $T had errors, see logs/clip_backup.err"; fi
done
# kashbots-report: tell the Admin Hub this run finished (never blocks or fails the run)
[ -x "$HOME/autoclip-pipeline/lib/kashbot.sh" ] && "$HOME/autoclip-pipeline/lib/kashbot.sh" "Backup Keeper" "" idle "${LAST:-run finished}" "run finished" >/dev/null 2>&1 || true
