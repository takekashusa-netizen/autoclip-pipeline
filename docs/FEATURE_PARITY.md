# Feature parity vs. the leading AI clipping tool, and the optimized flow

Internal. Buyer-facing copy never names competitors.
Their features come from their public pricing, product and changelog pages (checked 2026-12-02).
Our side was checked against this repo on 2026-12-02.

| Their feature | Ours | Status |
|---|---|---|
| AI clipping with a virality score | `clip_select` scoring + `scoring/batch_scorer.py`, 80/85/90 gates, score report | Have. We also use chat spikes and HUD game events (`studio.py signals`), which they don't |
| Multimodal clip finding (visual, audio, sentiment) | `visual_analysis`, `audio_analysis`, `moment_understanding`, chat + HUD signals | Have |
| Custom clip length | `clip_pipeline.sh --clip-length` | Have. Our data says keep talk clips under ~100 s (see below) |
| Auto hook | `studio.py hook-first`, `tighten --hook` | Have |
| Filler and silence removal | `studio.py tighten` | Have |
| Animated captions, brand template, custom fonts | `embedded-captions`, `presets/captions-style.json`, `studio/fonts`, `caption_emphasis` keyword highlights | Have |
| Captions in 20+ languages | `studio.py translate --langs ... --burn` | Have (premium) |
| Auto censor curse words | `studio.py brand-safe` | Have |
| Reframe to 9:16 / 1:1 / 4:5 / 16:9 with speaker tracking | `export_formats.py`, `face_tracking`, `studio.py podcast` (active speaker), `split` | Have |
| B-roll | HyperFrames engine b-roll | Partial: not automatic per keyword yet |
| AI titles, descriptions and hashtags per platform | `generate_clip_metadata` + `seo_finalize` + `seo_popular` | **Extended today** to Facebook (3 tags), X (280 chars, 2 tags) and LinkedIn (3 tags, 3,000 chars) |
| Post / schedule to YouTube, TikTok, IG, Facebook, LinkedIn, X from linked accounts | `lib/metricool_publish.py` (new): one Metricool post per platform, its own SEO text and best hour, client brands linked with Metricool's connect link (no passwords) | **Built today.** Needs a Metricool Advanced plan for the API and client connect links |
| Calendar | Metricool planner (each post comes back with a planner URL) | Have through Metricool |
| Analytics | Metricool analytics + `performance_analytics.py` + `studio.py learn` (per-creator ±10 score nudge) | Have. The learning loop needs 15+ posted clips with real views |
| Upload your own SRT | `retranscribe_from_final.py` / caption corrections | Partial |
| Duplicate-post protection | `dup_guard.py` | They don't have this |
| Done-for-you service with human second-pass review | Clip Studio | They don't offer this |

## What our own data says (Metricool, TakeKash brand, 2026-09-01 to 2026-12-02, 120+ TikToks)

- **Length:** talk/podcast clips of 30–100 s had the best median (about 400 views). Most hits fell in this range: 37.3K at 70 s, 12.3K at 35 s, 3.5K at 99 s. Five-minute (300 s) clips had a median of about 200 views and no breakouts. Default talk clips to 45–90 s; long cuts only when the story needs it.
- **Hooks beat labels:** gaming clips captioned "INSANE 🔥 5 hits, real audio-detected highlight" stayed flat at about 200–1,000 views. Top posts open with a specific claim or question tied to what's in the clip. Generated titles must name the actual moment, never a hit count.
- **Self-promo posts** (service ads, giveaways) got 98–132 views. Keep sales posts to roughly 1 in 10 and put the offer in a pinned comment or the bio instead.
- **Best hours (CT), from Metricool's audience data:** TikTok 10:00, 18:00, 12:00 (Wed–Fri strongest). YouTube 16:00, 15:00, 10:00. Facebook 10:00, 12:00. Instagram has no data because nothing has been posted there yet, even though it's connected; it borrows the TikTok hours until it has its own. Stored in `presets/best_times.json`; refresh weekly.
- **Unused reach:** Instagram and Facebook are connected to the TakeKash brand but have almost no posts. Every clip should go to all four connected networks. That more than doubles where each clip can show up, and costs nothing extra.

## The flow, end to end

1. Intake: client link → `clip_pipeline.sh` (chat + HUD signals for gaming).
2. Selection with the 80/85/90 gate, length target 45–90 s for talk and 20–60 s for gaming.
3. Tighten + hook-first + brand-styled captions (+ translate on premium).
4. Second-pass review (the human gate) → approve.
5. `prepare_instagram_hosting.py` puts the approved clip at a public takekash.com URL.
6. `metricool_publish.py post CLIENT URL --title ...`: one post per linked platform, each with its own `seo_finalize` text and the creator's best hour.
7. Each week: pull Metricool analytics into the feedback report and `studio.py learn`, and refresh `best_times.json`.

## Costs (checked 2026-12-02)

- Metricool Advanced: $53/mo (billed yearly) or $67/mo (billed monthly) for up to 15 brands. Needed for the API and for client connect links.
- An X account is a separate add-on at $10/mo per account. That's why X is only included on Scale and Unlimited.
- Free and Starter plans can still post through the Metricool connector in Claude (OAuth), but they have no client connect links and no API.
