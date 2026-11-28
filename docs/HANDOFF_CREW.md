# Handoff — Clip Crew + Command Center (2026-11-28, 2-hour unattended block 15:00–17:00 CT)

Read this first in every check-in. Log each finished item under "Done this block" and in
/home/claude/decisions-ledger.md. Never stall: if an item is blocked, write the blocker here and take the next one.

## State (verified 15:10 CT)
- autoclip-pipeline: `agents/` (Scout, Orchestrator, Clipper, Judge, Poster, Accountant), `crew.py`, MCP crew_* tools,
  `worker/crew_sync.py` (runs inside the Mac worker every 5 min). Full suite green locally (57) + GitHub Actions.
- takekash-site: `/api/crew-sync` + Command Center "Clip Crew" tab (storyboards, scores, approve, optional live post).
  Site tests green (crew-sync 10/10). Pushed to main; Netlify deploys from main.
- System table storage link now points to Backblaze B2 (Railway link removed).

## Mac (verified 15:29 CT with the owner)
- Pulled to latest; launchd worker installed (every 5 min, log ~/.takekash/macworker.log).
- TAKEKASH_TOKEN saved in ~/.takekash/engine.env (expires in 30 days; renew via Command Center -> Copy Mac key).
- `python3 worker/crew_sync.py once` -> pushed 0, applied 0: Mac <-> Command Center link works.
- The owner is running the first real plan: `crew.py plan <newest projects/*/raw/*.mp4> --job test1`.
- Fixed: "Copy Mac key" falsely said Copied when the browser blocked it; now waits and falls back to a select box.

## Queue (in order)
1. [BLOCKED: fetching the live site needs owner approval in this session] Confirm the Netlify deploy: GET https://takekash.netlify.app/api/crew-sync must return 401 JSON (not 404).
   If 404: check Netlify deploy status / function bundle errors, fix, push.
2. [DONE 15:35] Customer engine option: `CUSTOMER_ENGINE=crew` makes worker/actions_customer_job.py pick windows with the
   Clip Crew (lead + Judge, no owner gate: customer jobs are auto-approved at score >= CREW_QUEUE, else the best
   rule pick so the customer always gets their clip count). Default stays the current engine. Tests required.
3. [DONE 15:40] Accountant numbers: `crew.py report --refresh` runs fetch_youtube_stats.py first when YOUTUBE creds exist;
   document the metrics JSON format for any export (views, hold_3s, avg_pct_viewed, shares).
4. [DONE 15:45] Speed for long VODs (transcript was already cached as source.words.json; audio decoded once at 4 kHz; keyframe-only scene scan > 30 min): cache the source transcript once per job (`projects/<job>/crew/source.words.json`) so
   re-plans don't re-transcribe; skip scene detection above 3 h (or sample at 1 fps).
6. When test1 is in the Clip Crew tab: review the scores/storyboards against the source with the owner; tune
   CREW_TARGET_S / gate if clips are too long or too few. Then turn on CUSTOMER_ENGINE=crew (repo variable) only after one real customer-length run on the Mac looks right.
7. [WAITS ON 6] Site wording on how clips are picked: only after CUSTOMER_ENGINE=crew is on (customers get the
   classic engine today, so claims like 'starts on the strongest line' would not be true yet). Edit the existing
   'Only real moments' card; no new section (owner: don't overdo it / no repetition). Was: Clip Crew page section on takekash.com explaining how clips are picked (plain, one short block; no competitor names).
5. Re-run both test suites, push, update this file + ledger, send the owner a short status.

## Blocked on the owner (do not work around)
- Backblaze: verify email + set password (tab open in Chrome) → then create bucket/key, swap Netlify BUCKET_* values,
  owner pastes the 2 secret keys.
- Universe sign-in (tab open) → DNS A 75.2.60.5 + www CNAME takekash.netlify.app, transfer code.
- GitHub repo variables BUCKET_ENDPOINT/BUCKET_NAME/BUCKET_REGION: set to the Backblaze values once the bucket exists
  (the customer-job workflow now reads them; no code change needed).
- Approval-needing actions (web fetches of new hosts, sends, purchases) wait for the owner.

## Rules
Never name rival clipping tools. No dollar targets in docs. Don't type secrets into sites. Don't commit renders/
character art/voice files. Commit trailer: Co-Authored-By + Claude-Session lines. Push: git -c push.negotiate=true push.

## Done this block
- 15:10 Clip Crew sync (Mac ↔ Command Center) shipped and tested; Railway link removed.
- 15:35 Customer engine: CUSTOMER_ENGINE=crew path (crew plans, auto-picks best N, renders; falls back to classic). Default classic.
- 15:40 `crew.py report --refresh` + metrics JSON format documented.
- 15:45 Long-VOD speed: audio decoded once at 4 kHz, keyframe scene scan; workflow storage values now repo variables.
- Suite: 59 passed locally.
- 15:29 Mac connected: worker installed, key saved, crew sync verified; Copy Mac key fix pushed.
- 15:38 Check-in 1: no item doable unblocked. #1 needs owner approval to fetch the live site; #6/#7 wait on the owner's first crew job (test1); Chrome extension offline (can't see the Backblaze/Universe tabs).
- 16:15 Check-in 2: Mac key expiry warning (Mac log + Clip Crew tab, under 5 days); items 1/6/7 still waiting on the owner.
- 16:45 Check-in 3: crew.py now prints live progress (transcribing, signals, picks, Judge scores) to the terminal; stdout stays JSON.
- 17:05 Wrap-up: engine 60/60 + all site test files green; GitHub Actions green. Block closed.

## Open after this block (next session starts here)
1. Owner: run the first crew job (`crew.py plan <video> --job test1`), approve in the Clip Crew tab.
2. Then: tune CREW_TARGET_S / gate from test1, turn on CUSTOMER_ENGINE=crew (repo variable), then update the
   "Only real moments" card wording.
3. Owner: Backblaze verify + password -> bucket/key, repo variables + Netlify BUCKET_* values, 2 secret pastes.
4. Owner: Universe sign-in -> DNS + transfer code. Chrome extension must be connected.
5. Live-site check of /api/crew-sync + Copy Mac key fix (needs owner approval to fetch).
