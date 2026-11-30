#!/bin/bash
# One-command Mac setup for autoclip-pipeline that works on older macOS too (tested target: Intel, macOS 10.14 Mojave).
# Picks a Python that actually runs on this macOS (python.org 3.14+/3.15 installers need macOS 10.15+; their ctypes
# fails to load on 10.14, which breaks pip builds), makes .venv, installs the YouTube + worker packages, and checks it.
#   bash setup_mac.sh
set -e
cd "$(dirname "$0")"
# remove stray files a mis-pasted error log created in this folder (only if git doesn't track them)
for junk in "26.3" "=2.0.0" "[168" "cffi"; do
  if [ -f "$junk" ] && ! git ls-files --error-unmatch -- "$junk" >/dev/null 2>&1; then rm -f -- "$junk"; fi
done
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
  # 3.13.18+ are source-only (security phase): 3.13.17 is the last python.org .pkg, built for macOS 10.13 and later.
  PKG_URL="https://www.python.org/ftp/python/3.13.17/python-3.13.17-macos11.pkg"
  echo "No Python that runs on macOS $OSV yet: installing Python 3.13.17 (macOS 10.13+). Your Mac password is needed once."
  curl -fL -o /tmp/python-3.13.17.pkg "$PKG_URL"
  sudo installer -pkg /tmp/python-3.13.17.pkg -target /
  rm -f /tmp/python-3.13.17.pkg
  PY=/Library/Frameworks/Python.framework/Versions/3.13/bin/python3.13
  "$PY" -c 'import ctypes, ssl' || { echo "Python 3.13 installed but not working: send this output to Claude"; exit 1; }
fi
echo "Using $PY ($("$PY" --version)) on macOS $OSV"
rm -rf .venv && "$PY" -m venv .venv && source .venv/bin/activate
python -m pip install -q --upgrade pip
pip install -q --only-binary=:all: certifi google-auth-oauthlib google-api-python-client
# python.org Pythons don't use the macOS keychain: point SSL at certifi so downloads/uploads verify
python - <<'PY'
import ssl, urllib.request, certifi, googleapiclient, google_auth_oauthlib
urllib.request.urlopen("https://www.googleapis.com/", timeout=20, context=ssl.create_default_context(cafile=certifi.where())).close()
print("READY")
PY
