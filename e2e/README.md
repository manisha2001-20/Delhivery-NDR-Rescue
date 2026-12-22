# Browser checks

Run against a running API (with data, e.g. after `scripts/seed_demo.py`) and console.

```bash
cd e2e
npm install
mkdir -p shots
OPS_TOKEN=<the server's OPS_TOKEN> npm run workflows   # 14 workflows, desktop + phone, screenshots in shots/
npm run a11y                                          # axe-core WCAG 2.1 A/AA on 10 pages, desktop + phone
```
Environment: `BASE` (console, default `http://localhost:5173`), `API` (default `http://localhost:8000`), `BROWSER` (`msedge` default, or `chrome`). Uses the installed browser through playwright-core; nothing is downloaded. Both exit non-zero on a failure. Point `BASE`/`API` at the deployed URLs to check production. Note: the workflows create desk actions and sandbox data.
