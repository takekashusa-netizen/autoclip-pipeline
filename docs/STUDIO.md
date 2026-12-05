# GtaxZombies Clip Studio — feature pack

One command: `studio.py`. Tiers live in `presets/studio-tiers.json` (prices match the Fiverr gig).

| Feature | Command | Tier |
|---|---|---|
| Chat-proven moments (Poisson spike test + hype words) | `studio.py signals --job J --chat LOG\|--chat-url URL` | all |
| HUD game events (kills, multi-kills, squad wipes, wins, 2K threes/and-ones) | `studio.py signals --job J --game apex\|warzone\|nba2k --player GtaxZombies` | all |
| 90%+ score report (JSON + branded HTML "why it shipped") | automatic in `run` | all |
| Hook-first cold open (payoff in first 2 s) | `studio.py hook-first CLIP OUT` | standard+ |
| Best-frame thumbnail (16:9 + 9:16 cover) + 3 titles | `studio.py thumbs CLIP DIR` | standard+ |
| Brand-safe: bleep profanity, flag likely music | `studio.py brand-safe CLIP OUT` | standard+ |
| Split-screen facecam/gameplay 9:16 | `studio.py split CLIP OUT --cam x,y,w,h` | standard+ |
| Scheduled auto-post (TikTok/YouTube/IG via publish_scheduler) | automatic in `run` | premium |
| Multi-language captions (+ burned versions) | `studio.py translate CLIP --langs es,pt --burn` | premium |
| Weekly long-form compilation + YouTube chapters | `studio.py compile OUT --from-reports DIR` | premium |
| Sponsor media kit (real stats only) | `studio.py media-kit OUT.html` | premium |
| Learning loop (per-creator view model, ±10 nudge) | `studio.py learn --reports DIR` | premium |
| Podcast active-speaker crop | `studio.py podcast CLIP OUT` | premium |

## Normal use

```
./safe_run.sh ./clip_pipeline.sh JOB short-tiktok-raw --game apex --chat https://youtube.com/live/...   # signals feed selection
python3 studio.py run outputs/<folder> --tier premium --job JOB --cam 1500,60,380,280 --compile --media-kit
```
`--game`/`--chat` on clip_pipeline.sh write `projects/JOB/rough-cut/signals.json`; clip_select.py adds up to
+30 to windows holding a proven moment and adds windows for strong moments it missed. No signals file = old behaviour.

## Limits (honest)
- HUD regions are defaults for 1080p captures; calibrate with `studio.py game-events VIDEO --game apex --dump-crops /tmp/c`.
- Twitch VOD chat replay depends on yt-dlp; if Twitch returns nothing, log chat live and pass the file.
- Music check is a heuristic for review, not Content ID.
- Titles/translation need `ANTHROPIC_API_KEY`; without it titles use transcript fallbacks (marked).
- Learning loop refuses to adjust scores until 15+ published clips have real view counts.

Tests: `python3 -m pytest tests/test_studio.py -q` (19 tests, synthetic media).

## tighten — viral pacing + word-aligned hook, plan before render
Rules (strict, from word timestamps only):
- Dead air: any no-speech gap > 0.35 s is cut, words keep 0.08 s padding, spans < 0.25 s merge.
  A gap whose audio is clearly loud (game audio, hits, crowd) is KEPT: on gaming clips the play happens between words.
- Fillers: isolated um / uh / er / ah / hmm are cut.
- Hook (`--hook`): sentences scored by question (+3), number (+2), strong words (+2 each, max 4), "!" (+1),
  loudness (+0..2), 1.2–4 s long (else −3), not already in the first second. Best ≥ 3 becomes a cold open.
Workflow:
```
python3 studio.py tighten clip.mp4 --hook            # -> clip.cutlist.json + clip.storyboard.jpg (timecoded shots)
python3 studio.py tighten clip.cutlist.json --approve
python3 studio.py tighten clip.cutlist.json --render clip.tight.mp4
```
Editing the cut list after approval needs a new approval. Tier runs (standard/premium/owner) use tighten
unattended before hook_first; the pipeline's second-pass review is the approval there. Clips without speech are skipped.
Brand ads use the same gate: `brandad.py brief.json OUT --plan` → `--approve` → render.

## Made by TakeKash
Every clip the studio ships carries a small "Made by TakeKash" mark (studio/made_by.py), top-left inside the
platform safe zone, as the last render step of every tier. Set STUDIO_NO_MARK=1 only for a white-label order.

## Story videos (topic → storyboard JSON → MP4)
`motion.py story` turns a topic into a narrated, animated explainer with no paid render services.
1. **Director prompt** (`studio/motion/storyboard.py`, `SYSTEM_PROMPT`): Claude returns one JSON object only:
   palette, `character_sheet` (exact traits/clothing/art style, copied into every character scene's
   `image_prompt`), and scenes with `narration`, `visual` (title / bullets / stat / chart / quote / compare /
   character), `image_prompt`, `camera_motion`, `duration_seconds`. Rules: hook ≤ 3 s and 4–8 words, then
   10–15 words per scene (a cut every 4–5 s), CTA last, no competitor names. Model: `AI_MODEL_STORYBOARD`
   (default via `lib/ai_router.py`).
2. **Validation** normalises anything off-schema (unknown types/camera moves, missing chart data, bad colours)
   and prints pacing notes, so the renderer never guesses.
3. **Audio first** (`storyrender.py`): Kokoro voices each scene; each scene lasts exactly voice + 0.35 s.
4. **Render**: per-frame PIL motion graphics + camera move + 3-word karaoke captions + progress bar + cut
   flash, streamed into ffmpeg with the stitched voice (optional `--music` bed). 9:16, 16:9 or 1:1.
```
python3 motion.py story --topic "why one clipping tool beats six" --duration 30 --plan   # JSON + shot list + contact sheet
python3 motion.py story --script motion_work/out/kash_tour/storyboard.json --name ep01   # edit the JSON, then render
python3 motion.py story --script presets/story_example.json --aspect 16:9 --silent       # no voice, uses duration_seconds
```
Outputs go to `motion_work/out/<name>/` (storyboard.json, storyboard.md, contact.jpg, voice/, track.wav) and
`motion_work/out/<name>.mp4`. A 30 s 9:16 video renders in about a minute on CPU. Character scenes use
`motion_work/assets4/front.png` when present (from `motion.py assets`), otherwise a brand badge.
`image_prompt` is kept in the JSON so an AI image step can be added later without changing the schema.
