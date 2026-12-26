# Browser checks

Run against a running API (with data, e.g. after `scripts/seed_demo.py`) and console.

```bash
cd e2e
npm install
mkdir -p shots
OPS_TOKEN=<the server's OPS_TOKEN> npm run workflows   # 32 workflows, desktop + phone, screenshots in shots/
npm run a11y                                          # axe-core WCAG 2.1 A/AA on 12 pages, desktop + phone
```
`node dashboard.mjs [folder]` (with `BASE`, `API`, `OPS_TOKEN`) compares every card, chart and the downloaded CSV of the Overview with the API, for customer, simulated and evaluation conversations separately. It only reads.

`node security.mjs` checks sign-in, roles, the audit log, the public demo view and their accessibility. It opens accounts, so it is for an isolated server with an empty staff table and `PUBLIC_DASHBOARD=demo`, never for production.

Environment: `BASE` (console, default `http://localhost:5173`), `API` (default `http://localhost:8000`), `BROWSER` (`msedge` default, or `chrome`). Uses the installed browser through playwright-core; nothing is downloaded. Both exit non-zero on a failure. Point `BASE`/`API` at the deployed URLs to check production.

Writes: with `OPS_TOKEN` set, 6 customer-chat steps each simulate one eligible NDR against the TMS sandbox, and 6 more steps write, following [docs/PRODUCTION_PLAN.md](../docs/PRODUCTION_PLAN.md):
- one new sandbox NDR, used for all of them, so no existing conversation is opened;
- takeover, desk reply and hand-back;
- a simulator reply;
- a brand greeting changed and restored (the run fails if any setting differs afterwards);
- two simulated calls;
- a final takeover.

On a sandbox account that was used before, the chat steps meet parcels whose customer said STOP, or that were switched to online payment. The script checks that nothing is sent or written there, then takes the next parcel. On a Saturday it checks that a Sunday is refused and books Monday.

`READ_ONLY=1` skips all of them and sends no token; use it on production unless a write run has been approved.
