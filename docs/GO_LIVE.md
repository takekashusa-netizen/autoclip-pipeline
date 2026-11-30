# TakeKash — Go-Live Handoff (complete)

Updated Mon 2026-11-30. One document for getting TakeKash fully running and keeping it running: what's live, every
setup step in order (who does it, exact values, how to check it worked), how the system fits together, every
function and command, settings, daily operation, and fixes for common problems.

TakeKash sells clips: customers send a long video (stream, podcast, YouTube) and get short, high-impact vertical clips
back. Ads, KASH videos and the brand ad tools are internal, for TakeKash's own campaigns only.

## 1. Status right now

| Part | Status |
|---|---|
| Real website (takekash.netlify.app) | Live. Home, upload + link ordering, store, portal, Command Center, Clip Crew tab |
| takekash.com | NOT live: still points to the old Vercel copy. Fix in step A |
| Clip engine (GitHub Actions) | Live. Checks for orders on schedule; every run green |
| Mac worker (YouTube orders + Clip Crew sync) | Installed, runs every 5 min. Key saved 11-28 (renew by 12-28) |
| Clip Crew (agents, review, approve) | Built, tested (60 engine tests), Mac connected. First real run (test1) pending |
| Customer file upload | Built. Turns on when the 5 storage settings exist in Netlify (step C/D) |
| Storage | Railway trial bucket ends about Dec 4. Moving to Backblaze B2 (step C) |
| Customers | 0 so far. Takes off once A and C are done |

## 2. Go-live checklist (in this order)

Owner = needs your hands (sign-ins, passwords, secret keys). Claude = I do it once Chrome on the iMac is open with
the Claude extension connected. Nothing else is needed.

### A. Point takekash.com at the real site — Owner (5 min, works on the phone)
1. Sign in at web.univer.se/sign-in -> takekash.com -> DNS.
2. Delete records pointing to Vercel: A 76.76.21.21, CNAME cname.vercel-dns.com.
3. Add: A, name @, value 75.2.60.5 | CNAME, name www, value takekash.netlify.app.
4. Claude: in Netlify -> takekash -> Domain management, confirm takekash.com + www are listed (add if missing) and
   HTTPS is issued (automatic once DNS resolves; minutes, sometimes a few hours).
- Check: takekash.com shows "Your long videos, cut into short, high-impact clips" with the padlock.

### B. Move the domain off Universe (it is shutting down) — Owner gets the code, Claude does the move
1. Owner: in Universe, request the transfer / auth code for takekash.com. Keep it private.
2. Claude: start the transfer at the new registrar; the owner approves payment and the confirmation email.
3. Keep DNS identical at the new registrar (or delegate DNS to Netlify), so the site never goes down.
- Check: registrar shows takekash.com active; site still loads.

### C. Backblaze B2 storage (replaces Railway) — Owner 2 min, then Claude
1. Owner: open the Backblaze verification email, tap the link, set a password.
2. Claude: create a PRIVATE bucket (e.g. takekash-clips), and an application key limited to that bucket with
   read + write. Note the bucket's S3 endpoint (https://s3.<region>.backblazeb2.com) and region.
3. Browser CORS for uploads is applied automatically by the site on first use (no manual step).
- Check: bucket exists, key listed. The secret key is shown once: owner copies it straight into step D/E.

### D. Netlify settings (Site configuration -> Environment variables) — Claude + Owner pastes 2 secrets
| Name | Value | Who |
|---|---|---|
| BUCKET_ENDPOINT | https://s3.<region>.backblazeb2.com | Claude (replaces the Railway value) |
| BUCKET_NAME | the bucket name | Claude |
| BUCKET_REGION | e.g. us-west-004 | Claude |
| BUCKET_ACCESS_KEY_ID | Backblaze keyID | Owner pastes (mark secret) |
| BUCKET_SECRET_ACCESS_KEY | Backblaze applicationKey | Owner pastes (mark secret) |
Already set and kept: OWNER_EMAIL, STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET, mail settings. Then: Deploys ->
Trigger deploy. SITE_URL: switch to https://takekash.com after step A works.
- Check: the homepage shows the "Upload a file" tab (it only appears when storage is configured).

### E. GitHub (autoclip-pipeline -> Settings -> Secrets and variables -> Actions) — Owner pastes, Claude fills the rest
| Kind | Name | Value |
|---|---|---|
| Secret | BUCKET_ACCESS_KEY_ID | same Backblaze keyID |
| Secret | BUCKET_SECRET_ACCESS_KEY | same applicationKey |
| Secret | ANTHROPIC_API_KEY | add if not listed (lead + Judge models; the engine also works without it) |
| Variable | BUCKET_ENDPOINT / BUCKET_NAME / BUCKET_REGION | same as Netlify |
| Variable | CUSTOMER_ENGINE | classic now; crew after step H |
No code change is needed: the customer-job workflow reads these.
- Check: Actions -> customer-job -> run green on the next schedule.

### F. Mac settings (~/.takekash/engine.env, private) — Owner
Lines: TAKEKASH_TOKEN (saved 11-28), BUCKET_ENDPOINT, BUCKET_NAME, BUCKET_ACCESS_KEY_ID, BUCKET_SECRET_ACCESS_KEY
(required) and BUCKET_REGION (optional). Claude gives a one-line command that adds them from the clipboard, one at a time.
Then: `python3 worker/mac_customer_job.py status` shows "missing": [].
- Renew the Mac key every 30 days: Command Center -> Your Mac -> Copy Mac key, then re-save. The Clip Crew tab warns at
  5 days left.

### G. Email sending — Claude checks, Owner taps Allow if needed
- The site sends order, delivery and sign-in emails through one setting (MAIL_PROVIDER): resend (RESEND_API_KEY),
  relay, or outbox (free: the TakeKash Gmail sender in the owner's Google account).
- For outbox: script.google.com -> new project -> paste gmail-sender/Code.gs + appsscript.json -> run setup() once ->
  Allow. It sends every minute.
- Check: Command Center -> System shows the email sender healthy; a test order email arrives.

### H. First Clip Crew run, then crew for customers — Owner runs, Claude tunes
```
cd ~/autoclip-pipeline && git pull && V=$(ls -t projects/*/raw/*.mp4 | head -1) && python3 crew.py plan "$V" --job test1 && python3 worker/crew_sync.py once
```
Approve in Command Center -> Clip Crew. Claude reviews scores vs the video, tunes clip length / cutoff, then sets
the GitHub variable CUSTOMER_ENGINE=crew and updates the "Only real moments" homepage card to match.

### I. End-to-end test order — Owner + Claude
1. On takekash.com, order with a Google Drive link to a 10-30 min video, using your own email.
2. Tap "Start my clips" in the email. 3. Watch Command Center -> Clip jobs: waiting -> running -> delivered.
4. Download from the delivery email; the clips are 1080x1920 with captions and the "Made by TakeKash" mark.
5. Repeat with a file upload and with a YouTube link (YouTube goes to the Mac).
- Check: all three delivered; the uploaded source is deleted from storage after delivery.

### J. Railway — nothing to do
After C-F, nothing uses Railway. The trial ends by itself; nothing breaks.

## 3. How it works

1. A customer pastes a link or uploads a file on the homepage -> /api/clip-request (uploads first get a 2-hour
   signed upload URL from /api/upload-start and go straight to storage).
2. Confirmation email -> customer taps "Start my clips" -> /api/clip-confirm queues the job (paid jobs first).
3. Routing: Drive / Dropbox / uploads -> the cloud engine (GitHub Actions claims via /api/engine-queue with GitHub's
   own identity token). YouTube -> the owner's Mac (/api/mac-queue), because YouTube blocks cloud downloads.
4. The engine downloads, clips (classic engine, or the Clip Crew when CUSTOMER_ENGINE=crew), adds captions and the
   "Made by TakeKash" mark, uploads to storage, and reports progress (/api/engine-progress) and completion
   (/api/clip-job-done, signed per job).
5. The customer gets the delivery email; their portal (/portal) shows jobs and remaining allowance.
6. health-run checks the engine, queue and email every 15 min and emails the owner about new problems.

Owner's own content: Clip Crew on the Mac -> review in the Command Center -> approve -> the Mac renders -> post.

## 4. Function reference

### Website API (takekash-site/netlify/functions)
| Endpoint | What it does | Who calls it |
|---|---|---|
| /api/clip-request | Order clips from a link or uploaded file; sends the confirm email | Homepage |
| /api/upload-start | GET: are uploads on? POST: signed upload URL (video only, 1 MB-5 GB, 5/IP/day) | Homepage |
| /api/clip-confirm | Customer confirms; job queued; YouTube -> Mac queue | Confirm page |
| /api/engine-queue | Cloud engine claims jobs (GitHub identity token, paid first) | GitHub Actions |
| /api/mac-queue | Mac claims YouTube jobs (owner key) | Mac worker |
| /api/engine-progress | Step-by-step job progress | Engine / Mac |
| /api/clip-job-done | Signed completion callback; delivery email | Engine / Mac |
| /api/pubkey | Site public key for signed job tickets | Engine |
| /api/portal | Customer's jobs + allowance (sign-in token) | Portal |
| /api/store/checkout, claim, link, /api/billing-portal | Done-for-you clip packages + billing | Store |
| /api/crew-sync | Clip Crew review queue: push, decide, pull, applied (owner key) | Mac + Command Center |
| /api/admin-hub (+/signin) | Command Center data, owner sign-in by email link | Command Center |
| /api/track, /api/funnel | Page events in (allow-listed); funnel report (owner) | Site / Command Center |
| /api/chat (start, send) | Website help chat | Chat widget |
| /api/subscribe (+confirm), /api/unsubscribe | TakeKash Lists sign-ups | Forms |
| /api/mail-outbox (+ack) | Free Gmail sender pulls queued emails | Apps Script |
| /api/social-queue (+result) | Posting bridge for the Mac | Mac social bridge |
| /api/seo-auth, seo-generate, seo-member | SEO Studio sign-in, titles/tags, member presets | /seo |
| /api/ebook-* | Ebook store | /ebooks |

### Scheduled jobs (Netlify)
| Job | Every | Does |
|---|---|---|
| health-run | 15 min | Engine / queue / email checks; emails the owner new problems |
| lists-run | 15 min | Sends due email-sequence steps |
| social-run | 15 min | Due scheduled posts -> "post now" emails |
| analytics-run | 6 h | Snapshots the owner's YouTube channels for Stats |

### Clip engine and Mac (autoclip-pipeline)
| Command | What it does |
|---|---|
| python worker/actions_customer_job.py | Customer job runner (GitHub Actions customer-job workflow) |
| python3 worker/mac_customer_job.py once / install / uninstall / status | Mac worker: YouTube orders + Clip Crew sync, every 5 min |
| python3 worker/crew_sync.py once | Push crew review queues, apply Command Center approvals now |
| python3 crew.py plan VIDEO --job J [--clips N] [--platform] [--framing] | Clip Crew: Scout -> lead -> Clipper workers -> Judge -> review queue |
| python3 crew.py status / approve / render / post [--live] / report [--refresh] | Review, approve, render, post (test run unless --live), learn from views |
| python3 mcp_server.py | MCP tools for Claude: clipping + crew_plan / status / approve / render / post / report |
| python3 studio.py ... | In-house studio tiers (tighten, captions, brand-safe, thumbnails, Made by TakeKash) |
| python3 motion.py ... / studio/motion/brandad.py --plan / --approve | Internal campaign ads only (plan, approve, render) |
| python3 -m pytest tests -q | Full engine test suite (60) |

### Clip Crew roles
| Agent | Job |
|---|---|
| Scout | Topics, trending games, and what got views before |
| Lead (Orchestrator) | Clip count, exact windows on sentence and scene boundaries, delegates, checks, fix loop |
| Clipper | 9:16 cut (follows the speaker on talking videos), captions, tight cut plan, storyboard |
| Judge | Score /100 (hook, first 3 s, pacing, compliance, context); approve, revise or reject with a reason code; zero tolerance for slurs and defamation |
| Poster | Titles, descriptions and hashtags per platform; scheduled slots; test run unless live |
| Accountant | Real views and retention -> learning weights + examples for the next run |

### Command Center tabs (takekash.netlify.app/admin/hub)
Command Center (every feature as a button or command) - Overview - Clip jobs (status, requeue) - Clip Crew (review,
approve, post live) - Inbox (website chat) - Customers - Outreach - Orders - Streams - Stats - Social (scheduled
posts) - Email (lists and sequences) - System (engine, Mac, email health, links).

## 5. Daily operation
- Morning: Command Center -> Overview + Clip jobs. Anything red has an email from health-run too.
- Your own clips: crew plan -> approve in the Clip Crew tab -> post. Run crew report --refresh weekly.
- Keep the iMac on, awake and online while YouTube orders are possible (Energy settings: prevent sleep when plugged in).
- Every 30 days: renew the Mac key (the tab warns at 5 days).

## 6. Fixes for common problems
| Symptom | Cause | Fix |
|---|---|---|
| takekash.com shows the old site | DNS still points to Vercel | Step A |
| No "Upload a file" tab | Storage settings missing in Netlify | Step D + redeploy |
| YouTube orders stuck "waiting" | Mac asleep / off / key expired | Wake the Mac; mac_customer_job.py status; renew key |
| crew_sync says "site refused the key" | Mac key expired or wrong | Copy Mac key on the iMac, re-save |
| Customer got no email | Email sender down | System tab; re-run setup() in the Gmail sender |
| Cloud job failed | Bad link / private Drive file | Clip jobs -> requeue; ask the customer for a public link |
| Clip Crew tab empty | Mac hasn't pushed yet | python3 worker/crew_sync.py once |

## 7. Standing rules
- Never name rival clipping tools; say "competitors".
- No dollar revenue targets in documents.
- Claude never types secret keys or passwords into websites; the owner pastes them.
- Nothing renders without owner approval for TakeKash's own posts; nothing posts live unless the owner asks.
- Don't commit renders, character art or voice files to the public repo.
- Log every decision in the decisions ledger.
