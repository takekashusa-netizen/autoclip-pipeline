# Capability map: the Abacus AI carousel, against our system

Source: the carousel the owner sent on 2026-12-01 (the models slide and features 2 to 7). We did not sign up for or buy anything. Each feature is mapped to what already runs, what this pass built, and what needs an account or a paid key.

| Feature | What already runs | Built in this pass | Needs the owner |
|---|---|---|---|
| 1. Access to 100+ models | Claude runs every agent (Clip Crew, site chat, growth drafts). | Nothing. | Other providers need paid keys. Not added under the free-services rule. Approve a provider and its cost first. |
| 2. Full-stack apps, mobile apps and sites, Stripe-backed | Netlify site, Stripe checkout and webhook, store, partner program, Command Center, mobile app repo. | Nothing new. | Nothing. |
| 3. AI image and video generation | Mac ffmpeg renderer for clips; storyboard images in Clip Crew. | Nothing. Generation APIs cost money. | Pick one image or video provider and approve its cost. |
| 4. Presentations from one prompt | Slides and Docs artifact types can build a deck on request. | Nothing. | Name the deck (partner program, creators). It is a single prompt once you say go. |
| 5. Always-on supercomputer | Mac host: watchdog every 2 min, auto-update every 10 min, Mac silence alert after 45 min. | Nothing new. | Keep the Mac awake and on power. A sleeping Mac cannot be woken by us. |
| 6. Personal agent you message anywhere | Owner alerts by email (crew waiting, Mac silent, reconciliation). | Owner-only Telegram chat agent at `/api/agent-bot`: `/status`, `/waiting`, `/turnaround`, `/partners`, `/help`. Secret-checked; answers only the owner's chat. | Create a bot with BotFather, set `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `TELEGRAM_OWNER_CHAT_ID` in the site environment, then register the webhook to `/api/agent-bot`. WhatsApp needs a Meta Business setup and is not built. |
| 7. Parallel agents that fix bugs | Clip Crew runs several agents in parallel for clips; local parallel test runner (`scripts/test-all.sh`). | Daily test swarm (`.github/workflows/test-swarm.yml`): one parallel job per test file. A failure opens one `bug-swarm` issue or comments on it; a pass closes it. | Automatic fixing needs a model key in CI and a reviewed pull request. Not added: an unreviewed bot pushing to main is the risk. |

## Setup the owner still needs

1. Telegram: message BotFather, create the bot, and keep the token private.
2. Netlify site environment: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` (a long random string), `TELEGRAM_OWNER_CHAT_ID` (your chat with the bot).
3. Register the webhook with `secret_token` set to the same secret. Telegram then sends it on every update.
4. The site must be deployed. Netlify deploys have been skipped since 29 November, so the agent is not live until that is fixed.

## Costs and limits

- Telegram Bot API and the Netlify function: free within existing plans.
- Test swarm: about 40 short jobs a day. On a private repo these count against the monthly GitHub Actions minutes; check usage after the first week. If the minutes run short, reduce it to the test files that changed.
- Nothing in this pass uses a paid key or a new paid service.

## Not built, on purpose

- Automatic bug fixing by an agent: needs a model key and a review gate.
- Image and video generation, and extra model providers: paid; waiting for an approved provider.
- WhatsApp: needs a Meta Business account.
