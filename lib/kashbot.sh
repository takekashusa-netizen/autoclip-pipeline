#!/bin/bash
# Kash Bot reporter: tells the Admin Hub who you are, what your job is and what you are doing.
# usage: kashbot.sh "Job Title" "brief description" status "doing now" ["last step"]
#   status: working | idle | blocked | done   (description, doing and step may be empty)
# The token is read from $HANDOFF_TOKEN or from the file ~/.kashbot_token (never typed in chat).
TOKEN="${HANDOFF_TOKEN:-$(cat "$HOME/.kashbot_token" 2>/dev/null)}"
URL="${KASHBOT_URL:-https://takekash.com/api/handoff}"
[ -z "$TOKEN" ] && { echo "kashbot: no token (run the one-time setup)"; exit 2; }
[ -z "$1" ] && { echo 'usage: kashbot.sh "Job Title" "description" status "doing" ["step"]'; exit 2; }
BODY=$(python3 -c 'import json,sys;a=(sys.argv[1:]+[""]*5)[:5];print(json.dumps({"action":"report","who":a[0],"job":a[1],"status":a[2] or "working","doing":a[3],"step":a[4]}))' "$@")
curl -s -m 15 -o /dev/null -w "kashbot: %{http_code}\n" -X POST "$URL" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d "$BODY" || echo "kashbot: could not reach the site (will not stop your work)"
exit 0
