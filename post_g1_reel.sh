#!/usr/bin/env bash
# Uploads the full Raquan Game 1 highlight reel to YouTube as PRIVATE with a custom thumbnail (owner approved 2026-12-20).
cd "$(dirname "$0")" && source venv_pipeline/bin/activate
D=projects/nba2k_raquan/events_g1/reel; V=$D/TakeKash_Raquan_G1_Highlights.mp4; T=$D/TakeKash_Raquan_G1_Highlights.thumb.jpg
[ -f "$V" ] && [ -f "$T" ] || { echo "missing reel or thumbnail in $D"; exit 1; }
YT_PRIVACY=private python3 lib/youtube_publish.py upload "$V" \
 "NBA 2K27 Raquan: 18 PTS, 20 REB, 7 BLK Full Game Highlights | Every Play 89-54 Win" \
"NBA 2K27 Raquan Full Game Highlights: every point, rebound, assist and block from an 89-54 win. 18 points, 20 rebounds and 7 blocks in one reel.

What's in this NBA 2K27 gameplay video:
- Every bucket, rebound, assist and block, cut from the game's own stat feed
- Raquan's rebounding and shot-blocking clinic
- Clean audio, profanity bleeped

Watch me play live on Twitch: takekashgaming
More clips and tools: takekash.com

#NBA2K27 #NBA2K #2KGameplay #TakeKashGaming #Highlights" \
 "NBA 2K27,NBA 2K27 gameplay,NBA 2K27 highlights,2K27 rebounds,2K27 blocks,Raquan,TakeKash Gaming,NBA 2K full game,2K gameplay" "$T"
