# Browser checks

Run against a running API (with data, e.g. after `scripts/seed_demo.py`) and console.

```bash
cd e2e
npm install
mkdir -p shots
OPS_TOKEN=<the server's OPS_TOKEN> npm run workflows   # 17 workflows, desktop + phone, screenshots in shots/
npm run a11y                                          # axe-core WCAG 2.1 A/AA on 10 pages, desktop + phone
```
Environment: `BASE` (console, default `http://localhost:5173`), `API` (default `http://localhost:8000`), `BROWSER` (`msedge` default, or `chrome`). Uses the installed browser through playwright-core; nothing is downloaded. Both exit non-zero on a failure. Point `BASE`/`API` at the deployed URLs to check production.

Writes: with `OPS_TOKEN` set, 6 steps write, following [docs/PRODUCTION_PLAN.md](../docs/PRODUCTION_PLAN.md):
- one new sandbox NDR, used for all of them, so no existing conversation is opened;
- takeover, desk reply and hand-back;
- a simulator reply;
- a brand greeting changed and restored (the run fails if any setting differs afterwards);
- two simulated calls;
- a final takeover.

`READ_ONLY=1` skips all 6 and sends no token; use it on production unless a write run has been approved.
