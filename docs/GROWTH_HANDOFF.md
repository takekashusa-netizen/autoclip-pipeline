# TakeKash Growth Handoff: content trunk, channel branches, ABM

Updated Mon 2026-11-30. What's built and live in code, what each channel needs next, and the work queue.
Check-in sessions read this file, take the next open item, build, test, push, and log it here and in the ledger.

## Publishing status (checked 13:05)
- Every change is pushed to GitHub (takekash-site main). Netlify has SKIPPED every production deploy since about
  Nov 29 (last ready deploy ~Nov 28), so takekash.netlify.app still shows the older site: no /events, /partners,
  problem pages or footer links yet. No tool here can start a Netlify build; the owner opens
  app.netlify.com/projects/takekash/deploys -> "Trigger deploy" (or re-enables builds / checks the plan's usage).
- Another session (TakeKash Edge, 11-30) is moving the site to the owner's Mac behind a Cloudflare edge; when that
  goes live it serves this same repo, so everything here publishes with it. takekash.com must point at ONE of the two:
  Netlify (GO_LIVE step A) or the Edge (scripts/mac-host/deploy-edge.mjs). Owner decides.

## The tree
Content is the trunk: every clip we cut (ours and customers') is the raw material for every branch. Each branch is
measured: links carry a source tag (?ref=...) or a partner code (?r=...), and the Command Center Overview shows
"Growth tree (30 days)" with visits and orders per branch, and "Where customers come from" per platform.

| Branch | Source tags | Built | Next |
|---|---|---|---|
| Content (trunk) | yt, tt, ig, fb, x, twitch | Ads labelled + hosted; Clip Crew for daily proof clips; post_ads.py | Connect TikTok/Instagram; daily proof posts |
| SEO | search (auto-detected from Google/Bing/DuckDuckGo referrers) | /events and /partners pages with meta + sitemap | One page per buyer problem (below) |
| SEM | gads / cpc / ppc -> paid_search | Tracking ready | Owner sets a budget and approves before any ad runs |
| Media / PR | press / pr / media | Tracking ready | Press page + pitch list |
| Influencers | partner (creator kind) + ABM "creator" segment | /partners sign-up, creator ABM opener | Add 10 creator accounts in ABM |
| Affiliates | partner (affiliate kind) | /partners, order credit, rewards owed board | Owner sets PARTNER_COMMISSION_PCT in Netlify |
| Referrals | partner (referral kind) | 3 extra clips each, granted from the Command Center | Mention in delivery email |
| Email | email / newsletter | TakeKash Lists + sequences | "Events & speakers" list + 3-step sequence |
| ABM | abm, li | 19 researched accounts, personalized /events?acct= pages, engagement per account | Add contacts; send openers |

## ABM: TakeKash for Events & Speakers
- Why this segment: bureaus already ask speakers for 5-10 vertical social clips (15-45 s) a year; most event video
  views happen after the live date; one keynote yields several standalone clips.
- Accounts (Command Center -> Outreach -> Target accounts): tier 1 = Speakers Bureau of Canada, Premiere Speakers
  Bureau, BigSpeak, Washington Speakers Bureau, All American Entertainment, Ai4; tier 2-3 = the rest of the 2026
  rankings plus RETCON and TechCrunch Events. Add any account (bureau, organizer, sponsor, creator) from the same card.
- Tone (every message): agree with their goal, show the work, no hard sell. Each segment has an opener; "Copy
  opener + link" puts it on the clipboard with the account's own page link.
- Offer: send one talk, get 3 clips free. Ongoing work quoted per event or per roster.
- Stages: target -> engaged (automatic on first visit) -> pilot -> client / paused.
- Contacts: the owner adds a role or a public business email per account. Nothing is scraped. Sending is done by the
  owner (or by Claude only when the owner says "send").

## Next improvements (check-ins pick these up after the queue)
14. Clip proof on /events from a real speaker talk once the owner approves a sample (needs a recording the owner may use).
15. [DRAFTED 11-30: docs/LINKEDIN_DRAFTS.md; Social-tab entry and posting wait for LinkedIn] LinkedIn: one post per problem page for the TakeKash page (draft text in the Social tab; posting needs LinkedIn connected).
16. [BUILT 11-30, shows only at 3+ partners: /api/partner?board=1] Partner leaderboard on /partners (top partners by orders, first names only) once there are 3+ partners.
17. [DONE 13:00] Weekly growth email to the owner: growth tree + accounts engaged + rewards owed (Mondays).

## Work queue (in order)
1. Owner: connect TikTok + Instagram (Supermetrics links), fix takekash.com DNS (GO_LIVE step A).
2. Owner: set PARTNER_COMMISSION_PCT in Netlify (any whole number) so affiliate/creator terms show the rate.
3. [DONE 12:15: /keynote-clips /conference-clips /podcast-clips /stream-clips] Claude: SEO pages, one per buyer problem, each with the same clip proof and a CTA:
   /events (done), "keynote clips for social", "conference session clips", "podcast clips", "stream clips".
4. [DONE 12:30] Claude: email "Events & speakers" list + 3-step sequence (day 0 sample offer, day 3 what bureaus ask for, day 7
   case clip), created in the Command Center Email tab.
5. [DONE 12:35] Claude: press page (/press: one-paragraph story, logo, the 3 proof clips, contact) + ?ref=press links.
6. [DONE 12:55: docs/SEM_DRAFT.md; launches only when the owner names a daily budget] Claude: SEM draft (keywords: speaker clips, keynote clips, conference video clips, podcast clips service, stream
   clips service; final URLs with ?ref=gads). Nothing goes live without the owner's budget and approval.
7. [DONE 12:25] Claude: add the partner link to the delivery email ("share your link, you both get 3 extra clips").
8. [DONE 12:45] Store orders: credit partner codes on paid packages too (Stripe metadata), so affiliate commission is automatic to
   track.

9. [DONE 12:48] Claude: accept Vimeo links (most event and keynote recordings live there) if the engine's downloader supports them; tests.
10. [DONE: only the local 'ws' package was missing; npm install fixes it; suite green] Claude: diagnose tests/edge-tunnel.test.mjs (missing module); fix only if it's a missing file reference, never the tunnel design.
11. [DONE 12:52: +14 accounts incl. Texas series, PNC, Ryan, Redstone, Adobe] Claude: sponsor-segment ABM research: brands with recurring sponsored speaker series; add verified accounts (tier 2-3).
12. [DONE 12:55] Claude: Command Center "Growth" card on the Command Center tab linking each branch's tools (ABM, Partners, Lists, SEO Studio, Social).
13. [DONE 11-30 wrap-up] Claude: end of block: both test suites, push, update handoff PDF, send the owner a summary.

Unattended block: Mon 11-30, 12:05-16:15 CT, check-ins every ~30 min.


## Done log
- 11:57 ABM: accounts, personalized /events pages, engagement counting, Command Center board (tests 11/11).
- 12:20 Growth tree + Partners program (referral / affiliate / creator), search-referrer detection, sitemap (tests 11/11).
- 12:25 Delivery email invites customers to /partners (referral).
- 12:15 SEO problem pages live (4), in sitemap, attributed (tests 11/11). Empty ignored folders left in takekash-site/clips/ (safe to delete by hand).
- 12:15-12:55 Shipped: SEO problem pages, Events email sequence, /press, partner credit on paid orders, Vimeo links, +14 ABM accounts, Command Center Grow links, SEM draft. All site tests green (incl. edge tunnel).
- 13:00 Weekly growth email to the owner (Mondays 8:07 CT).
- 13:20 System upgrade (owner asked "upgrade this system completely / A+"): nightly encrypted backups (backup.mjs, tests 8/8), auto-publish to the self-hosted Mac (auto-update.sh, tested ff/rollback/skip), uptime watch workflow (autoclip-pipeline), partner terms + privacy policy update. Owner's A+ checklist is in the "TakeKash System Review — Nov 30" doc.
- 2026-11-30 (site 3fb6b8a): Clip Crew waiting-clip alert (crew-alert-run, hourly) and checkout delivery statement. Open: first real run for turnaround measurement.
- 2026-11-30 13:15 check-in: no buildable open Claude item left. 14 needs owner approval of a recording; 15 posting needs LinkedIn; 16 built and gated. Blocker: owner actions in the handoff (Netlify deploy first).
- 2026-11-30 15:50 (site 5f56b86): partner share kit on /partners. Live after the Netlify deploy.
- 2026-11-30 16:15 final wrap-up: queue closed. Live status: pending the Netlify deploy (store statement, share kit, leaderboard).
