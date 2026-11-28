# TakeKash Clip Crew

Role-based agents that turn one long video into approved, posted, tracked Shorts. Code: `agents/`, CLI: `crew.py`,
MCP tools: `mcp_server.py` (crew_*). Tests: `tests/test_crew.py`.

## Roles
| Agent | Job | Hands off (validated in `agents/schemas.py`) |
|---|---|---|
| Scout | Topics from the transcript, trending games, learned topic weights | brief |
| Orchestrator (lead) | Decides clip count, snaps windows to sentences and shot changes, delegates, checks workers, runs the fix loop | task |
| Clipper (workers, parallel) | 9:16 cut (speaker-follow or centre), word slice, captions, tightened cut plan + storyboard | clip_result |
| Judge | Hook, first 3 s, pacing, compliance, context → APPROVE / REVISE / REJECT + failure codes | verdict |
| Poster | SEO pack per platform, scheduled slots; dry run unless `--live` | posts.json |
| Accountant | Joins posts to real metrics; updates learning weights + few-shot examples | report.json, crew_learning.json |

## Rules that keep it reliable
- **No model touches media math.** Timestamps come from word timings; the lead model picks candidates by index only.
  FFmpeg does every cut.
- **Bounded fix loop.** Failure codes: WEAK_HOOK, SLOW_START, MID_SENTENCE_CUT, MISSING_CONTEXT, TOO_LONG, TOO_SHORT,
  BAD_PACING, COMPLIANCE_RISK, WORKER_ERROR. Fixable codes get a deterministic repair, max `CREW_MAX_REVISIONS` (2).
- **Signal fusion.** Audio energy spikes, pauses and shot changes (`agents/signals.py`) boost windows and tag the
  transcript the lead model reads.
- **Zero tolerance.** Slurs, or review flags for defamation, unsafe content, or misleading out-of-context cuts → REJECT.
  Mild profanity is bleeped at render and censored in captions.
- **Owner approval.** Only APPROVE clips scoring ≥ `CREW_QUEUE` (70) reach the review queue. Render refuses anything
  not approved or edited after approval (fingerprint lock). Every approve and skip is stored as a label.
- **Unit cost.** Every model call's tokens are on the board; the review sheet shows tokens per approved clip.
  Cheap model for bulk work, strongest model only for picks and QA (`lib/ai_router.py`); the system prompt is cached.
- **Flywheel.** Accountant weights (features, topics, archetypes) and top performers feed the next run's Scout,
  Judge and lead prompt. Retention (`hold_3s`, `avg_pct_viewed`) outranks raw views when provided.

## Run
```
python3 crew.py plan <video.mp4> --job <job>      # review queue: projects/<job>/crew/APPROVAL.md
python3 crew.py approve <job> [--only clip01,clip03]
python3 crew.py render <job>
python3 crew.py post <job> [--live]
python3 crew.py report <job> [--metrics metrics.json]
```
Offline by default without `ANTHROPIC_API_KEY` (rule-based lead and judge). `CREW_NO_LLM=1` forces it.
