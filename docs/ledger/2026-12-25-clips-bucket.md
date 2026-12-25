# Ledger entries: 2026-12-20 and 2026-12-25

## 2026-12-20: Raquan clips, bleeping, soundboard, multistream plan
- NBA 2K Raquan clips are cut only around moments the game itself credits to him (stat bar PTS/REB/AST ticks plus the play feed: Rebound, Block, Made Shot, Assist). Turnovers never go in highlights; they are a separate bloopers series.
- Game 1 done: 26 highlight clips, 4 bloopers (projects/nba2k_raquan/events_g1/). Games 2-5 not yet run.
- Every clip gets profanity bleeped before posting (lib/bleep.py; slurs included; mild words like damn/hell left alone). Sound over the bleep: soundboard (--board) or synthesized cartoon sounds (--sound).
- Soundboard (lib/soundboard.py): 1,256 CC0 sounds imported (Wyzowl SFX Kit 320, UI sound set 936). Copyrighted meme sounds (e.g. Finesse) are not used: Content ID risk.
- Multistream plan: Xbox -> Elgato -> OBS -> Restream (Standard plan, 3 channels) -> Twitch, Facebook, TikTok. Xbox party chat output = Headset & speakers. Waiting on: Elgato model, which Mac runs OBS, TikTok stream key.

## 2026-12-20: auto-run rule
- Owner rule: finished work that passes its checks posts automatically (no waiting for approval). lib/kash_autorun.sh (launchd every 30 min via scripts/install_autorun.sh) finishes bleeping, builds reel/thumbnail, checks (reel length, audio, thumbnail under 2 MB, no bleep errors), then uploads the reel to YouTube as private with custom thumbnail. Status: logs/autorun_status.txt.
- Every posted clip/video needs a custom thumbnail and SEO title/description. Bloopers stay held until the owner says go.

## 2026-12-25: clips go to the storage bucket, smaller NBA 2K Game 1 re-encodes
- Why: the takekash.com site volume (500 MB) was full, so clip uploads were refused (507) and posting stalled. Decision (owner): keep it running by moving clips out to the storage bucket and shrinking the clips we make.
- Site side: all 26 clips moved to the bucket (volume now about 63 MB used). takekash.com/clips/status shows where clips are, how many, and the space left; downloads carry an x-clip-source header (bucket or volume).
- Mac side: the 26 Raquan Game 1 clips were re-encoded to about half size (119 MB instead of 239 MB, same 1080x1920 and length, quality kept) in projects/nba2k_raquan/events_g1/vertical_small/. The originals in vertical/ are untouched. lib/stage_raquan.sh now uploads from vertical_small/ when it exists (copy in patches/stage_raquan.use-vertical_small.sh). The hourly run already pushed g1_23 to g1_26 into the bucket.
- Bloopers stay held until the owner says go.
