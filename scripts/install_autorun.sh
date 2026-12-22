#!/usr/bin/env bash
# Installs the auto-run job: every 30 minutes (and at login) it finishes, checks and posts finished work. Safe to re-run.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.takekash.autorun.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$ROOT/logs"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.takekash.autorun</string>
  <key>ProgramArguments</key><array><string>/bin/bash</string><string>$ROOT/lib/kash_autorun.sh</string></array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:$ROOT/venv_pipeline/bin</string></dict>
  <key>RunAtLoad</key><true/>
  <key>StartInterval</key><integer>1800</integer>
  <key>StandardOutPath</key><string>$ROOT/logs/autorun_launchd.log</string>
  <key>StandardErrorPath</key><string>$ROOT/logs/autorun_launchd.log</string>
</dict></plist>
PL
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "auto-run installed: checks every 30 min. Status: tail $ROOT/logs/autorun_status.txt"
