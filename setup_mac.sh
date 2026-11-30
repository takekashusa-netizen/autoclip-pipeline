#!/bin/bash
# One-command Mac setup for autoclip-pipeline that works on older macOS too (tested target: Intel, macOS 10.14 Mojave).
# Picks a Python that actually runs on this macOS (python.org 3.14+/3.15 installers need macOS 10.15+; their ctypes
# fails to load on 10.14, which breaks pip builds), makes .venv, installs the YouTube + worker packages, and checks it.
#   bash setup_mac.sh
set -e
cd "$(dirname "$0")"
OSV=$(sw_vers -productVersion); MAJOR=$(echo "$OSV" | cut -d. -f1); MINOR=$(echo "$OSV" | cut -d. -f2)
OLD=0; if [ "$MAJOR" = "10" ] && [ "$MINOR" -lt 15 ]; then OLD=1; fi
PY=""
for c in python3.13 python3.12 python3.11 python3.14 python3.15 python3; do
  p=$(command -v "$c" || true); [ -z "$p" ] && continue
  v=$("$p" -c 'import sys;print("%d.%d"%sys.version_info[:2])' 2>/dev/null || true)
  if [ "$OLD" = "1" ] && { [ "$v" = "3.14" ] || [ "$v" = "3.15" ]; }; then continue; fi
  if "$p" -c 'import ctypes, ssl' 2>/dev/null; then PY=$p; break; fi
done
if [ -z "$PY" ]; then
  echo "No Python that runs on macOS $OSV yet."
  [ "$OLD" = "1" ] && echo "Install Python 3.13 ('macOS installer for macOS 10.13 and later'): opening the page..." && open "https://www.python.org/downloads/latest/python3.13/"
  exit 1
fi
echo "Using $PY ($("$PY" --version)) on macOS $OSV"
rm -rf .venv && "$PY" -m venv .venv && source .venv/bin/activate
python -m pip install -q --upgrade pip
pip install -q --only-binary=:all: google-auth-oauthlib google-api-python-client
python -c "import googleapiclient, google_auth_oauthlib; print('READY')"
