# TakeKash cost policy: free by default, paid only for a paid order

Rule: every service runs on its free tier. A service moves to a paid plan only when a paid order cannot be delivered without it, and the owner approves the upgrade first. No paid service is added for growth experiments, backups or storage alone.

| Need | Service | Free by default? | Paid only when |
|---|---|---|---|
| Site hosting and functions | Netlify | Yes (free plan) | Traffic or build minutes exceed the free allowance and a paid order is waiting |
| Card payments | Stripe | No monthly fee; a fee applies per successful payment | Always: it only costs when a customer pays |
| Email | Resend (free allowance), or TakeKash relay once live | Yes | Sending volume passes the free allowance |
| Backups | The owner's Mac (local folder, encrypted) | Yes: no cloud storage bought | Only if the owner adds BACKUP_ENDPOINT for an off-site copy |
| Uptime watch | GitHub Actions (public repo) | Yes | Not expected |
| Public site on the owner's Mac | takekash-site self-host (scripts/mac-host) | Yes: runs on hardware the owner already has | Never; it is the fallback |
| Clip rendering | Mac worker and the owner's own hardware | Yes | Not expected |

Storage on the Mac: backups use fixed slots (31 day slots plus `latest`), so the backup folder stays bounded. Logs are trimmed automatically when free disk space drops below 2 GB (autopilot). Renders and working files are kept until the owner decides what to delete; nothing is deleted without the owner's confirmation.

Owner checklist:
1. Confirm the Netlify plan is still free before a paid order needs more capacity.
2. Keep BACKUP_ENDPOINT empty unless an off-site copy is wanted; the local backup folder is already in place.
3. Before any service upgrade, ask: does a paid order need it right now? If not, do not upgrade.
