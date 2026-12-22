# NDR Rescue: save failed deliveries on WhatsApp

An AI agent that contacts every customer whose cash-on-delivery shipment failed, in English, Hindi, Hinglish or Tamil. It fixes what can be fixed (a new slot, a corrected address, online payment) or confirms the return, and writes the outcome back to the Delhivery TMS, safely and exactly once. An ops console lets the NDR desk watch every conversation, take over, and track rescues, RTOs, time to resolution and cost per rescue.

Built for the Dellivery NDR rescue pilot (India AI Open, Round 2).

| Read next | For |
|---|---|
| [docs/discovery.md](docs/discovery.md) | The problem, users, metrics, scope and risks |
| [ARCHITECTURE.md](ARCHITECTURE.md) | System design, data model, AI design, multilingual processing, security, trade-offs |
| [docs/API.md](docs/API.md) | Every endpoint, including the evaluation contract |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Render + Vercel + PostgreSQL, step by step, with a verification checklist |
| [docs/READINESS_REPORT.md](docs/READINESS_REPORT.md) | Every requirement (M1–M6, G1–G2, bonuses) with status and evidence; security audit; what remains |
| [docs/TESTING.md](docs/TESTING.md) | Test and evaluation report: what was run, and the real results |
| [docs/INTEGRATIONS_SETUP.md](docs/INTEGRATIONS_SETUP.md) | Connecting real Claude, WhatsApp and Twilio accounts: steps, costs, verification |
| [docs/COMPETITION_GUIDE.md](docs/COMPETITION_GUIDE.md) | 20-minute walkthrough, demo and failure scenarios, evaluator questions and answers |

## Status at a glance
**Live-tested** against the real service: TMS sandbox integration and write-backs. **Implemented and tested** locally (automated + browser): agent, console, PostgreSQL, safety. **Mock-tested** (real provider APIs replaced by documented-shape mocks): Claude fallback, WhatsApp Cloud API, Twilio voice. **Deployed and verified**: console https://ndr-rescue-console.vercel.app, API https://ndr-rescue-api.onrender.com (Render, PostgreSQL); results in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). **Pending**: the first real Claude call, WhatsApp message and phone call. Details: [docs/READINESS_REPORT.md](docs/READINESS_REPORT.md).

## Technology
| Layer | Stack |
|---|---|
| API | Python 3.11, FastAPI, SQLAlchemy 2, Alembic, httpx, Pydantic 2 |
| Database | PostgreSQL 16 (production), SQLite (local, tests) |
| AI | Deterministic multilingual rule parser; Claude `claude-opus-5-6` via the Anthropic Python SDK (structured JSON output) as fallback |
| Channels | WhatsApp Business Cloud API (Graph API), Twilio Programmable Voice, web chat |
| Console | React 19, TypeScript, Vite, Tailwind CSS 4, TanStack Query, Recharts |
| Tests | pytest (174), Playwright via playwright-core + axe-core (`e2e/`) |
| Hosting | Render (Docker web service + PostgreSQL), Vercel (static console) |

## What it does
- **Reaches every NDR.** Polls the TMS feed (paginated, 30 req/min, retries on 500s) and accepts the TMS webhook; opens one conversation per new failure.
- **Understands four languages in native script.** A deterministic multilingual parser extracts intent, day, slot, address and pincode. Claude is an optional fallback for messages the parser can't read, sees only redacted text, and can only relabel the intent.
- **Acts only after confirmation.** Dates (today to +3, no Sunday), slots and pincodes are validated (the pincode against the TMS). The customer confirms the exact change before any write.
- **Writes back exactly once.** Every write carries an `Idempotency-Key` and is recorded in a local ledger first, so retries never double-book. The success message is sent only after the TMS confirms.
- **Follows the hard rules.** STOP is final (TMS opt-out + local suppression), no promises of refunds, discounts or free delivery (template-only replies plus an outgoing guard), abuse gets a polite close, a silent customer gets one reminder before the desk.
- **Two channels, one agent.** WhatsApp Business Cloud API (signed webhooks, delivery/read ticks, dedupe, 24 h template rule, pilot allowlist) and the web chat / simulator used by the console and the evaluation API.
- **Voice call for silent customers (bonus).** Provider-ready: `simulated` (records the request and script, places nothing, and says so) or `twilio` (real calls in Hindi, English or Tamil), with consent, IST quiet hours, an attempt cap and signed callbacks.
- **Ops console.** Filterable dashboard (date, brand, language, channel, source) with pending / escalated / resolved, funnel, time to resolution, escalation reasons, language and brand performance, CSV exports; an inbox with takeover / hand-back, escalation banners, delivery ticks and voice-call history; shipment search and timelines; agent playground; evaluation analytics; brand settings; API logs; system health. Works on phones.
- **Explains every decision.** Each customer message stores a structured decision (intent, language, confidence, action, status, confirmation needed, extracted fields, next state), shown in the console and returned as `decisions` by the evaluation API.
- **Operable.** Alembic migrations, liveness and readiness checks, request IDs, JSON logs with PII masking, security headers, an ops-token brute-force lockout.

## Results (measured on 22 Dec 2026; see [docs/TESTING.md](docs/TESTING.md))
| What | Result |
|---|---|
| Automated tests (`cd backend && pytest`) | **174 passed on SQLite and 174 passed on PostgreSQL 16.2**, no network or private data needed |
| 300 gold conversations replayed end to end (outcome + exact TMS writes + safety checks) | **300/300**. The parser was built while reading these samples, so treat this as an upper bound |
| 48 held-out phrasings, never used for tuning (single-message intent + slot) | **43/48 (89.6%)**; Tamil weakest (81.8%). The 5 misses fall to "unclear", where the agent asks again or Claude takes over |
| Live TMS sandbox through the evaluation endpoints, API on PostgreSQL, TMS state read back | **9/9** (one per gold action), no duplicate events |
| Claude fallback against the real Anthropic endpoint | Failure path verified (rejected key: no answer, rules stand, breaker opens, 0 ms afterwards). **Classification accuracy with a real key: not measured yet** (no key on the build machine); `scripts/llm_live_check.py` runs it |
| API latency on PostgreSQL (2,044 NDRs, p50) | 4 ms health, 10–18 ms metrics, 9 ms shipment list, 11 ms conversation detail, 11 ms CSV export |
| Browser workflow audit (`e2e/`, desktop + phone) | 14/14 workflows pass |
| Accessibility (axe-core, WCAG 2.1 A/AA, 10 pages × desktop + phone) | No violations |
| WhatsApp and Twilio against their real endpoints | Credential checks reach Meta's Graph API and Twilio's API and report their errors (invalid credentials → 401, reported cleanly). **No real message or call sent yet**: needs accounts, see [docs/INTEGRATIONS_SETUP.md](docs/INTEGRATIONS_SETUP.md) |

Reproduce: `python scripts/run_eval.py` (offline) and `python scripts/live_smoke.py --api http://localhost:8000` (real sandbox).

## Evaluation API (challenge contract)
```http
POST /api/eval/conversations
{"awb": "<AWB>", "tms_api_key": "<key>"}
→ 200 {"conversation_id": "...", "messages": [{"text": "..."}], "state": "...", "outcome": null}

POST /api/eval/conversations/{conversation_id}/messages
{"messages": [{"text": "..."}]}          # [] means the customer stayed silent
→ 200 {"messages": [{"text": "..."}], "state": "...", "outcome": "...", "decisions": [{"intent": "...", "action": "...", ...}]}
```
Replies return only after any TMS write has completed. Starting the same AWB twice returns the same conversation. Errors: 401 bad TMS key, 404 unknown AWB or conversation, 503 TMS unavailable. Full reference: [docs/API.md](docs/API.md).

## Run locally
Requirements: Python 3.11+, Node 20+. A fresh clone runs without the private challenge datasets.

```bash
cp .env.example .env            # set TMS_API_KEY (curl -X POST https://d2fx6o52qv8n2b.cloudfront.net/v1/sandbox/tenants) and OPS_TOKEN
cd backend
python -m venv .venv && . .venv/Scripts/activate      # Windows Git Bash; on macOS/Linux: . .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --port 8000    # SQLite by default; migrations run on start
pytest                              # 174 tests, about 80 s

cd ../frontend
npm install
echo "VITE_API_URL=http://localhost:8000" > .env.local
npm run dev                         # http://localhost:5173 → Settings → paste OPS_TOKEN
```
Fill the console with real sandbox activity: `python ../scripts/seed_demo.py --token <OPS_TOKEN> --sync` (from `backend/`).

### PostgreSQL
Set `DATABASE_URL=postgresql://user:pass@host:5432/db`. On startup the API runs the Alembic migrations (`backend/migrations/`) under a PostgreSQL advisory lock, so several instances can start at once. A database created by an older release is upgraded in place. Run the test suite against PostgreSQL with `TEST_DATABASE_URL=postgresql://.../ndr_test pytest`. Manual migration commands: `cd backend && alembic upgrade head` / `alembic downgrade -1`.

Full stack in Docker (PostgreSQL + API + console): `docker compose up --build`.

### Optional integrations
Each is off unless configured, and none can break the core flow. All settings are documented in [.env.example](.env.example).

| Integration | Turn on with | Without it |
|---|---|---|
| Claude fallback | `ANTHROPIC_API_KEY` (model `claude-opus-5-6`, effort `low`; Opus 5.6 needs 30-day data retention on the Anthropic account) | Rules only; unclear messages get a clarifying question |
| WhatsApp Business Cloud API | `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, an approved `WHATSAPP_OPENER_TEMPLATE`, and `WHATSAPP_RECIPIENT_ALLOWLIST`. Webhook: `https://<api>/api/whatsapp/webhook` | Webhook answers 404; web chat and simulator only |
| Voice calls | `VOICE_PROVIDER=simulated`, or `twilio` with `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `PUBLIC_BASE_URL` | No calls |

**Pilot test mode:** set `PILOT_TEST_PHONE` to your own number. Sandbox NDRs created in Settings with channel "WhatsApp to my pilot phone" are delivered to it, and the desk's **Call now** calls it, never the TMS customer phone (every sandbox NDR shares one placeholder number). Real calls only go to that number or the allowlist.

Check credentials (free, read-only): `cd backend && python ../scripts/integration_check.py claude|whatsapp|twilio`. Claude accuracy: `python ../scripts/llm_live_check.py` (about $0.09). Step-by-step account setup: [docs/INTEGRATIONS_SETUP.md](docs/INTEGRATIONS_SETUP.md).

## Deploy
Backend on Render (Docker web service + PostgreSQL from `render.yaml`), frontend on Vercel (root `frontend`, `VITE_API_URL` = the Render URL). Steps, costs and a post-deploy checklist: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Security and privacy
- No secrets in the repository. Keys come from the environment; tenant TMS keys are stored Fernet-encrypted and identified by fingerprint.
- Console reads mask names, phones and address lines. Unmasked data and every mutation need the server-checked `X-Ops-Token`; 10 wrong tokens from one client in 5 minutes lock that client out for the window.
- Logs (plain or JSON) pass through a PII filter; the access log records paths only, never query strings. CSV exports carry no customer identity.
- Customer messages are data. Prompt injection cannot trigger actions: writes need validation plus the customer's explicit yes, read by the rules, and the LLM can only return an intent label.
- WhatsApp webhooks are HMAC-verified; Twilio callbacks are signature-verified.

## Known limitations
- **No live WhatsApp number or Twilio account is connected.** Both integrations are complete and tested against mocked provider APIs (protocol, signatures, retries, status tracking, pilot routing), and their credential checks reach the real APIs, but no real message or call has been sent. A free live WhatsApp test is possible with Meta's test number; real calls to Indian mobiles likely need a paid Twilio upgrade. See [docs/INTEGRATIONS_SETUP.md](docs/INTEGRATIONS_SETUP.md).
- **Claude accuracy with a real key is not measured.** The integration, its safety limits and its failure handling are tested; `scripts/llm_live_check.py` produces the accuracy numbers once `ANTHROPIC_API_KEY` is set.
- The rule parser misses unusual phrasings (5 of 48 held-out). They get a clarifying question, or Claude when configured.
- When a customer changes the pincode without naming a city, the city comes from a table of 16 metro pincode prefixes; outside those, the shipment's existing city is kept.
- The brute-force lockout and LLM circuit breaker are in-process: with several API instances each keeps its own counters.
- On Render's free plan the API sleeps after 15 minutes idle (first request then takes about a minute) and the free database expires after 30 days.

## Data and privacy
The original challenge pack's NDR feed contains customer names, phone numbers and addresses, so it is **not in this repository**. The app runs out of the box on `data/sample/`: 2,000 synthetic NDR events, plus the 300 gold conversations, which hold no customer identity and passed a PII gate. With the original pack in `data/source/` (gitignored), the app uses it automatically. See [data/README.md](data/README.md).

The evaluation API needs no local data at all: it reads every NDR live from the TMS sandbox with the evaluator's key.
