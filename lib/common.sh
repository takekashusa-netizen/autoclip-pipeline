#!/usr/bin/env bash
# lib/common.sh — sourced by run_pipeline.sh and every skills/*/run.sh.
# Central place for path resolution + job-state access so skills never
# duplicate this logic or touch job.json directly.

# Resolve repo root regardless of where this is sourced from.
COMMON_SH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PIPELINE_ROOT="$(cd "${COMMON_SH_DIR}/.." && pwd)"

# Real, permanent fix: launchd-invoked processes (the background dashboard
# service, com.takekash.dashboard) do NOT inherit an interactive shell's
# PATH — Homebrew's bin dirs are typically missing from it. Confirmed
# tonight as the root cause of finalize.sh's "ffmpeg: command not found"
# failures, which only happened when the pipeline was resumed automatically
# via the background service, never when run by hand from a real Terminal.
# Prepend the common Homebrew locations (Apple Silicon + Intel) plus
# standard local bins, deduped, so every skill sourcing this file resolves
# ffmpeg/ffprobe regardless of the invoking environment's PATH.
for _extra_bin in /opt/homebrew/bin /opt/homebrew/sbin /usr/local/bin /usr/local/sbin; do
  case ":$PATH:" in
    *":$_extra_bin:"*) ;;
    *) [[ -d "$_extra_bin" ]] && PATH="$_extra_bin:$PATH" ;;
  esac
done
export PATH
unset _extra_bin
jobstate_cmd() { python3 "${PIPELINE_ROOT}/lib/jobstate.py" "$@"; }
export -f jobstate_cmd

log() { echo "  [$(date +%H:%M:%S)] $*"; }
export -f log

job_dir()      { echo "${PIPELINE_ROOT}/projects/$1"; }
job_raw_dir()  { echo "${PIPELINE_ROOT}/projects/$1/raw"; }
job_work_dir() { echo "${PIPELINE_ROOT}/projects/$1/work"; }
job_render_dir() { echo "${PIPELINE_ROOT}/projects/$1/render"; }
export -f job_dir job_raw_dir job_work_dir job_render_dir

# Find the raw source file for a job (first file in projects/<job>/raw/).
job_raw_file() {
  local job="$1"
  local dir; dir="$(job_raw_dir "$job")"
  if [[ -s "${dir}/source.mp4" ]]; then echo "${dir}/source.mp4"; return 0; fi
  # Never the downloader's own notes or half files: on Linux "find" listed source_url.json first, and the
  # pipeline tried to clip that instead of the video.
  find -L "$dir" -maxdepth 1 -type f ! -name '.*' ! -name '*.json' ! -name '*.part*' ! -name '*.ytdl' ! -name '*.txt' ! -name '*.vtt' ! -name '*.srt' 2>/dev/null | sort | head -n1 || true
}
export -f job_raw_file

state_init()      { jobstate_cmd init "$1" "$2" "$3"; }
state_get()       { jobstate_cmd get "$1" "$2" "${@:3}"; }
state_set()       { jobstate_cmd set "$1" "$2" "$3"; }
state_step_done() { jobstate_cmd step-done "$1" "$2"; }
state_mark()      { jobstate_cmd mark "$1" "$2" "$3" "${4:-}"; }

# Marks which stage a job is currently in — separate from job.json's
# step-done tracking, this is what the live tracker (track.sh) reads for
# "what's happening right now" + percent/detail when available. Fine to
# call with no percent for coarse stage transitions (e.g. "extracting
# audio") — cut_engine.py calls progress.report() directly with real
# percentages during the actual whisper pass, since only Python has
# visibility into per-segment progress.
progress_report() {
  local job="$1" stage="$2" detail="${3:-}"
  python3 "${PIPELINE_ROOT}/lib/progress.py" "$job" "$stage" "$detail" 2>/dev/null || true
}
export -f progress_report

# Aborts if free space on the pipeline volume is less than N x raw file size.
# Default margin=4 covers rough-cut render + graphics render + captions
# render + scored render existing briefly before prune runs.
check_disk_space() {
  local job="$1" margin="${2:-4}"
  local raw
  raw="$(job_raw_file "$job")"
  [[ -z "$raw" ]] && return 0

  local raw_bytes avail_bytes required_bytes
  raw_bytes=$(stat -L -c%s "$raw" 2>/dev/null || stat -L -f%z "$raw")
  avail_bytes=$(df -P "${PIPELINE_ROOT}" | awk 'NR==2{print $4*1024}')
  required_bytes=$(( raw_bytes * margin ))

  if (( avail_bytes < required_bytes )); then
    echo "abort: insufficient disk space for job '${job}'" >&2
    echo "  need ~$(( required_bytes / 1024 / 1024 )) MB, have $(( avail_bytes / 1024 / 1024 )) MB free" >&2
    return 1
  fi
}
export -f check_disk_space

# Portable timeout — macOS's stock bash has no `timeout` command at all
# (that's GNU coreutils, not BSD userland); using it directly caused a
# real failure tonight ("timeout: command not found"), silently treated
# as a genuine timeout by the same code path meant to catch actual
# hangs. This works on any bash without extra dependencies: run the
# command in the background, race it against a sleep-then-kill watcher,
# return the real command's exit code (or the kill's, if it timed out).
#
# Usage: run_with_timeout 120 ffmpeg -nostdin -y -i in.mp4 out.mp4
run_with_timeout() {
  # Real, permanent fix: the old version could hang forever on wait
  # even after the real command had already exited - confirmed directly
  # tonight, a completed ffmpeg run left this stuck for 20+ minutes with
  # no ffmpeg process left alive at all. This version polls the real
  # process with kill -0 instead of trusting wait to always return.
  local timeout_sec="$1"; shift
  "$@" &
  local cmd_pid=$!
  local elapsed=0
  while kill -0 "$cmd_pid" 2>/dev/null; do
    sleep 1
    elapsed=$((elapsed + 1))
    if [[ "$elapsed" -ge "$timeout_sec" ]]; then
      kill -9 "$cmd_pid" 2>/dev/null
      wait "$cmd_pid" 2>/dev/null
      return 124
    fi
  done
  wait "$cmd_pid" 2>/dev/null
  return $?
}
export -f run_with_timeout

# Load a format config value, e.g. format_get short-tiktok-raw captions.preset
format_get() {
  local format="$1" path="$2"
  python3 - "$PIPELINE_ROOT/formats/${format}.json" "$path" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
cur = data
for part in sys.argv[2].split("."):
    if isinstance(cur, dict):
        cur = cur.get(part)
    elif isinstance(cur, list) and part.isdigit():
        i = int(part)
        cur = cur[i] if i < len(cur) else None
    else:
        cur = None
print(cur if cur is not None else "")
PY
}
