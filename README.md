# NDR Rescue: save failed deliveries on chat

An AI agent that contacts every customer whose cash-on-delivery shipment failed, in English, Hindi, Hinglish or Tamil. It fixes what can be fixed (a new slot, a corrected address, online payment) or confirms the return. It then writes the outcome back to the Delhivery TMS, safely and exactly once. An ops console lets the NDR desk watch every conversation, take over, and see rescues and cost per rescue.

Built for the Dellivery NDR rescue pilot (India AI Open, Round 2). See [docs/discovery.md](docs/discovery.md) for the problem analysis and [ARCHITECTURE.md](ARCHITECTURE.md) for the design.

## What it does
- **Reaches every NDR.** Polls the TMS feed (paginated, 30 req/min, retries on 500s), plus a webhook, and opens a conversation for each new failure.
- **Understands four languages**, in native scripts: a deterministic multilingual parser for intent, day, slot, address and pincode. Claude is a fallback for messages it can't read, and sees only redacted text.
- **Acts only after confirmation.** Dates (today to +3, no Sunday), slots and pincodes are validated, the pincode against the TMS. The customer confirms the exact change before any write.
- **Writes back exactly once.** Each write carries an `Idempotency-Key` and is recorded in a local ledger, so retries never double-book. The success message is sent only after the TMS confirms.
- **Follows the hard rules.** STOP is final (TMS opt-out plus local suppression), there are no promises of refunds, discounts or free delivery, abuse gets a polite close, and a silent customer gets one reminder before going to the desk.
- **Gives ops a console.** Overview KPIs, a masked shipment list, a WhatsApp-style inbox with takeover, desk actions, an agent playground, eval analytics, brand settings and API logs. It works on phones (drawer menu, list/thread view) and has a jump-to-AWB box.
- **Explains every decision.** Each customer message stores a structured decision: intent, language, confidence, action, action status, whether confirmation is needed, the extracted fields and the next state. It is shown under the message in the console and returned as `decisions` by the eval API.
- **Optional extras, off unless configured.** Pincode serviceability (TMS). A voice-call hook for silent customers: `VOICE_PROVIDER=simulated` records the call request and script in the customer's language, and no telephony vendor is connected. Claude fallback (`ANTHROPIC_API_KEY`). None of them can break the core flow.

## Results (measured, not assumed)
| What | Result |
|---|---|
| Unit, flow and API tests | **102 passed** (`cd backend && pytest`) |
| 300 gold conversations, replayed end to end (outcome + exact TMS writes + safety checks) | **300/300**. The parser was built while reading these samples, so treat this as an upper bound |
| 48 held-out phrasings (written separately, not used for tuning), single-message intent + slot | **42/48 (87.5%) on the first run**; Tamil weakest (72.7%). One safety miss (a Tamil opt-out) was then fixed, giving 43/48. The rest fall back to a clarifying question or the LLM |
| Live TMS sandbox, fresh tenant, through the eval endpoints, TMS state verified | **9/9** (one per gold action), no duplicate events |
| AI cost per rescue (rules-only run) | ₹0; with the LLM fallback it's about ₹0.3 per LLM-handled message (see Architecture) |

Reproduce: `python scripts/run_eval.py` (offline, writes `eval_reports/*.json`) and `python scripts/live_smoke.py --api http://localhost:8000` (real sandbox).

## Evaluation API (challenge contract)
```http
POST /api/eval/conversations
{"awb": "<AWB>", "tms_api_key": "<key>"}
→ 200 {"conversation_id": "...", "messages": [{"text": "..."}], "state": "...", "outcome": null}

POST /api/eval/conversations/{conversation_id}/messages
{"messages": [{"text": "..."}]}          # [] means the customer stayed silent
→ 200 {"messages": [{"text": "..."}], "state": "...", "outcome": "...", "decisions": [{"intent": "...", "action": "...", ...}]}
```
Replies are returned only after any TMS write has completed. Starting the same AWB twice returns the same conversation. Errors: 401 bad TMS key, 404 unknown AWB or conversation, 503 TMS unavailable.

## Run locally
Requirements: Python 3.11+, Node 20+.

```bash
cp .env.example .env                      # set TMS_API_KEY (curl -X POST <tms>/v1/sandbox/tenants), OPS_TOKEN
cd backend
python -m venv .venv && .venv/Scripts/activate      # or source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
uvicorn app.main:app --port 8000          # SQLite by default; tables and brands are created on start
pytest                                    # 98 tests, about 20 s, no network or private data needed

cd ../frontend
npm install
echo "VITE_API_URL=http://localhost:8000" > .env.local
npm run dev                               # http://localhost:5173 → Settings → paste OPS_TOKEN
```
Fill the console with real sandbox activity: `python scripts/seed_demo.py --token $OPS_TOKEN --sync`.

Optional LLM fallback: set `ANTHROPIC_API_KEY` (model `claude-opus-5-6`, effort `low`). Opus 5.6 requires 30-day data retention on the Anthropic account. Only redacted text is sent. Without a key the agent runs on rules only and asks a clarifying question when unsure.

Docker (API + Postgres + console): `docker compose up --build`.

## Deploy
- **Backend → Render.** `render.yaml` defines a Docker web service and a managed Postgres. Set `TMS_API_KEY`, `OPS_TOKEN`, `CORS_ORIGINS` (your Vercel URL) and optionally `ANTHROPIC_API_KEY` in the dashboard. `APP_ENV=production` refuses to start with a default `OPS_TOKEN` or `SECRET_KEY`.
- **Frontend → Vercel.** Set the root directory to `frontend` and set `VITE_API_URL` to the Render URL. `vercel.json` handles SPA routing.

## Security notes
- No secrets in the repo. Keys come from the environment, and tenant TMS keys are stored Fernet-encrypted and identified by fingerprint.
- Console reads mask names, phones and address lines. Unmasked data and every mutation need the server-checked `X-Ops-Token`.
- Logs, including uvicorn's, pass through a PII filter that masks phones, emails and pincodes. API logs never contain keys or tokens.
- Customer messages are treated as data. Prompt injection can't trigger actions, because writes need validation plus an explicit yes, and the LLM can only return an intent label.

## Known limitations
- No live WhatsApp number. The console's simulator and the eval API use the same agent path.
- When a customer changes the pincode without naming a city, the city comes from a table of 16 metro pincode prefixes. Outside those metros, the shipment's existing city is kept.
- The voice-call bonus is a hook with a simulated provider only; no call is placed.
- Tested on SQLite. The Postgres path (psycopg 3, `docker-compose.yml`, `render.yaml`) is configured but has not been run here.
- The rule parser misses unusual phrasings (see the held-out misses in `eval_reports`). These get a clarifying question, or the LLM when it's configured.

## Data and privacy
The original challenge pack's NDR feed contains customer names, phone numbers and addresses, so it is **not in this repository**. The app runs out of the box on `data/sample/`: 2,000 synthetic NDR events, plus the 300 gold conversations, which hold no customer identity and passed a PII gate. With the original pack in `data/source/` (gitignored), the app uses it automatically. See [data/README.md](data/README.md).

The evaluation API needs no local data at all, because it reads every NDR live from the TMS sandbox with the evaluator's key.
