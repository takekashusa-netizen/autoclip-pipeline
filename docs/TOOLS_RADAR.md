# Tools and agents radar

Standing rule: keep scanning for tools, connectors and agents that make the flow hands-free. Each candidate gets one decision (adopt, trial, watch, skip) and a reason. Build our own replacement when an outside tool fails. Prefer free or self-hosted. Never migrate a working pipeline without a test run first.

## 2026-12-01 scan

Scan quality: mostly listicles and directories. Check each candidate against its own documentation before relying on it.

| Item | Kind | What it does | Decision | Reason |
|---|---|---|---|---|
| Typefully (connector) | Connector, connected 2026-12-01 | Schedules posts to X, LinkedIn, Substack, Threads, Bluesky and Mastodon | Adopt | Account connected (Take Kash). No social accounts linked yet, so no drafts can be created. Owner must link LinkedIn (and any others) inside Typefully. Nothing published or scheduled. |
| n8n | Self-hosted workflow tool | Visual automations on your own machine | Trial on the Mac, localhost only | Can be self-hosted. Could take scheduled glue work off paid steps. Check its license for our use first. Bind to localhost so no home network detail is exposed. |
| Mastra | Open-source TypeScript agent framework | Agents, tools and workflows in TypeScript | Watch | Same language as the Netlify functions. Use for new agents only. |
| CrewAI | Open-source multi-agent framework (Python) | Role-based agent crews | Watch | Clip Crew already works as multi-agent. Compare patterns, do not swap. |
| Open-source multi-agent video editor | Reference project | Takes raw footage and a style instruction, then runs agents over multimodal model calls | Study for the Clip Crew Orchestrator | Model calls scale with footage length. Add a cost line to COST_POLICY.md if we use it. |
| Supermetrics plugin | Plugin | Read-only ad analytics; campaign changes need owner approval | Hold | Our Supermetrics connector is already connected. Use the plugin once an ad account exists. |
| Hyper Marketing, Windsor.ai, AdWhispr plugins | Plugins | Broad ad and marketing bundles | Skip for now | Overlap with the connected Supermetrics and MailerLite. Revisit when paid ads are live. |
| Kit, Migma | Email connectors | Email marketing | Skip | MailerLite is already connected. A second email tool means a second place to manage lists. |

## Already connected

- Zapier: glue across 9,000+ apps. Keep as the fallback for paid steps.
- MailerLite: email and automations.
- Supermetrics: marketing analytics and social publishing, once accounts are connected.

## Standing criteria

1. Free or self-hosted first.
2. Replace an outside tool only when it fails, and test the replacement first.
3. One tool per job. No second tool for a job a connected tool already covers.
4. Nothing exposes the home network. No home IP, Wi-Fi or network detail in anything built.
