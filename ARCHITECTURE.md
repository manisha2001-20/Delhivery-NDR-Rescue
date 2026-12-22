# Architecture

## System

```mermaid
flowchart LR
  subgraph Outside
    WA[WhatsApp Cloud API]
    TW[Twilio Voice]
    E[Challenge evaluator]
    UI[React ops console<br/>Vercel]
  end
  subgraph API[FastAPI backend on Render]
    MW[RequestContext middleware<br/>request id, JSON log, security headers, stats]
    EV[/api/eval/*/]
    OPS[/api/* console + reports/]
    WH[/api/whatsapp/webhook<br/>HMAC verified/]
    VC[/api/voice/*<br/>signature verified/]
    CS[Conversation service<br/>locks, suppression, timeline]
    AG[NdrAgent<br/>state machine]
    NLU[Rule NLU<br/>en / hi / hinglish / ta]
    LLM[Claude fallback<br/>redacted text, label only,<br/>timeout, retry, breaker]
    TPL[Approved templates<br/>+ outgoing guard]
    EX[TmsExecutor<br/>validate, idempotency ledger]
    TC[TmsClient<br/>30/min limiter, retry, backoff]
    OB[WhatsApp outbox<br/>24 h rule, allowlist, retries]
    VO[Voice service<br/>consent, quiet hours, cap]
    JOB[Scheduler<br/>sync, reminders, retries,<br/>outbox flush, call retries]
  end
  DB[(PostgreSQL<br/>Alembic migrations)]
  TMS[Delhivery TMS sandbox]
  CL[Claude API]

  E --> EV --> CS
  UI --> OPS --> CS
  WA --> WH --> CS
  TW --> VC --> VO
  CS --> AG --> NLU
  AG -- unclear only --> LLM --> CL
  AG --> TPL
  AG --> EX --> TC --> TMS
  CS --> OB --> WA
  CS --> VO --> TW
  JOB --> TC
  JOB --> OB
  JOB --> VO
  CS --> DB
  EX --> DB
```

The evaluation API, the console simulator and WhatsApp all go through the same conversation service and agent, so what the evaluator measures is exactly what a WhatsApp customer gets.

## One customer message

```mermaid
sequenceDiagram
  participant Cu as Customer
  participant S as Conversation service
  participant A as Agent
  participant X as Executor
  participant T as TMS
  Cu->>S: "kal shaam ko bhej do"
  S->>S: opted out? human mode? (then stay silent)
  S->>A: on_message
  A->>A: rules: intent=reattempt, date=+1, slot=evening
  A->>A: validate date & slot (no Sunday, today..+3)
  A-->>Cu: "Confirm kar lein: kal (Budhvar 23 Dec) shaam ko… Sahi hai?"
  Cu->>S: "haan"
  S->>A: on_message (AWAITING_CONFIRMATION)
  A->>X: execute(reattempt, {date, slot})
  X->>X: key = hash(tenant, awb, ndr, action, payload); stored as pending
  X->>T: POST /reattempt (Idempotency-Key)
  T-->>X: 200 REATTEMPT_SCHEDULED
  X->>X: action succeeded, shipment & timeline updated
  A-->>Cu: "Ho gaya…" (sent only after the 200)
```

If the TMS keeps failing (5xx or network errors after retries), the action stays `pending`. The customer is told "we couldn't complete this yet, our team will follow up", and the conversation goes to the desk. The scheduler retries with the **same** key. When the write succeeds, the customer gets the confirmation.

## Conversation states

```mermaid
stateDiagram-v2
  [*] --> WAITING_FOR_CUSTOMER: opener sent
  WAITING_FOR_CUSTOMER --> COLLECTING_SLOT: wants re-attempt, no day/slot
  WAITING_FOR_CUSTOMER --> COLLECTING_ADDRESS: address issue
  WAITING_FOR_CUSTOMER --> AWAITING_CONFIRMATION: complete request
  COLLECTING_SLOT --> AWAITING_CONFIRMATION
  COLLECTING_ADDRESS --> VALIDATING_PINCODE: bad or unserviceable pincode
  VALIDATING_PINCODE --> AWAITING_CONFIRMATION
  COLLECTING_ADDRESS --> AWAITING_CONFIRMATION
  AWAITING_CONFIRMATION --> PROCESSING_ACTION: customer says yes
  AWAITING_CONFIRMATION --> WAITING_FOR_CUSTOMER: customer says no
  PROCESSING_ACTION --> RESOLVED: TMS 2xx
  PROCESSING_ACTION --> RTO_CONFIRMED: TMS 2xx (rto)
  PROCESSING_ACTION --> HUMAN_HANDOFF: TMS unavailable
  WAITING_FOR_CUSTOMER --> HUMAN_HANDOFF: silent after one reminder / unclear x3 / action not allowed
  WAITING_FOR_CUSTOMER --> CLOSED: abuse
  WAITING_FOR_CUSTOMER --> OPTED_OUT: STOP (from any state)
  OPTED_OUT --> [*]
```

## Key decisions

| Decision | Why |
|---|---|
| **Rules first, LLM second** | 300 labelled conversations showed the request space is narrow: 9 outcomes, 5 reasons. A deterministic parser is free, instant and testable, so cost per rescue stays near ₹0. Claude (`claude-opus-5-6`, effort `low`, JSON-schema output) is called only for messages the rules cannot classify. |
| **The LLM never writes customer text** | Replies come from approved templates in 4 languages. That makes "never promise refunds, discounts or free delivery" true by construction. An outgoing guard still checks every message, including desk replies and brand greetings. |
| **LLM gets redacted text** | Names, phone numbers, emails, address segments and digit runs are removed before the call (`core/pii.py`, tested). The model sees `[NAME] here. [ADDRESS]`. Customer text is wrapped as data, so instructions inside it are ignored, and the LLM cannot trigger writes or supply an address. |
| **Two-layer idempotency** | The TMS dedupes on `Idempotency-Key`. We also keep a unique ledger (`actions.idempotency_key`) written *before* the call, so a repeated "yes", a retried request or a restarted worker never double-books. |
| **Reply only after the TMS confirms** | The success template is chosen from the TMS response, never from intent. |
| **Per-key rate limiter** | A sliding window of 30 calls per 60 s per API key, shared by sync, eval and desk calls. 429 `Retry-After` blocks the window. |
| **Poll + webhook** | The webhook is accepted, but the TMS team says it drops events, so a poller (every 10 min by default) is the source of truth. Upserts are idempotent on (tenant, ndr_id). |
| **Multi-tenant by API key** | Each evaluator request brings its own `tms_api_key`. Tenants are keyed by a SHA-256 fingerprint, and the key is stored Fernet-encrypted. |
| **PII masked in the console by default** | Names, phones and address lines are masked unless the server-checked `X-Ops-Token` is present. Logs pass through a PII filter. |

## Data model

PostgreSQL in production, SQLite for local runs and tests; the schema is owned by Alembic (`backend/migrations/versions/0001_initial_schema.py`, `0002_channels_delivery_status_voice_calls.py`) and checked against the models by a test.

| Table | Holds | Integrity |
|---|---|---|
| `tenants` | One per TMS API key (evaluators bring their own); key Fernet-encrypted | unique key fingerprint |
| `brands` | Tone, languages, allowed actions, greeting/sign-off, voice-call toggle | unique name |
| `customers` | Masked name, phone **hash** (salted), language preference | unique (tenant, phone_hash) |
| `shipments` | TMS view of the shipment: status, payment, address, next attempt, opt-out | unique (tenant, awb) |
| `ndr_events` | Each delivery failure from the feed or webhook | unique (tenant, ndr_id): idempotent upserts |
| `conversations` | State machine position, mode (ai/human), outcome, channel, pending action, context | one live conversation per AWB |
| `messages` | Every inbound/outbound message, structured decision, WhatsApp id and delivery status | unique `external_id`: WhatsApp retries are dropped |
| `actions` | The write ledger: action, payload, status, TMS response | unique `idempotency_key`, written **before** the TMS call |
| `timeline_events` | Human-readable history per shipment (contacted, replied, wrote, failed, voice call…) | append-only |
| `opt_outs` | Local STOP suppression list | unique (tenant, phone_hash) |
| `api_logs` | Every TMS call (method, path, status, latency, retries) with keys removed | |
| `llm_usage` | Tokens and cost of each Claude call | feeds cost per rescue |
| `eval_runs`, `eval_results` | Offline evaluation runs and per-sample scores | |
| `voice_calls` | Attempt, provider, status, language, script, error, keypress | unique provider call id |

Concurrency: a per-conversation lock serialises messages for one customer; the idempotency ledger plus the TMS `Idempotency-Key` make a repeated "yes", a retried request or a restarted worker safe; 20 parallel starts for one AWB produce one conversation (tested on PostgreSQL). Migrations take a PostgreSQL advisory lock, so two instances starting together cannot race.

## Multilingual processing

1. **Script and language detection.** Devanagari → Hindi, Tamil script → Tamil, Roman text with Hindi function words (`kal`, `shaam`, `bhej`, `haan`, `nahi`…) → Hinglish, otherwise English. The conversation keeps the customer's language; every reply template exists in all four.
2. **Normalisation.** Unicode NFC normalisation and lower-casing; spelling variants live in the lexicons themselves (`sham`/`shaam`, `parso`/`parson`/`parsu`, `परसों`/`परसो`).
3. **Extraction with per-language lexicons** (`agents/nlu_rules.py`): intent keywords, relative days (`kal`, `parso`, `நாளை`, `कल`), weekdays, slots (`subah`, `शाम`, `மாலை`), pincodes, address segments, STOP words in every script, abuse lists. Ambiguous words are handled explicitly: Hindi `kal` is "tomorrow" in a scheduling context; bare English "sun" is not Sunday ("when the sun goes down", Hinglish "sun bhai" = "listen").
4. **Validation** of the extracted fields (date window, no Sunday, slot set, pincode format, then TMS serviceability).
5. **Fallback.** If no rule fires, Claude classifies a redacted copy (below); if that is unavailable or unsure, the agent asks a clarifying question in the customer's language, and after three unclear turns hands over to the desk.

## AI design: what Claude may and may not do

| Claude can | Claude cannot |
|---|---|
| Relabel an unclear message with one of 13 intents (JSON schema output) | Write any customer-facing text (replies are templates) |
| Suggest a relative day, weekday or slot, which the rules then validate | Confirm an action: an LLM "yes" in `AWAITING_CONFIRMATION` is ignored; consent comes only from the rules reading the customer's words |
| Report a confidence; below `LLM_MIN_CONFIDENCE` (0.6) the answer is ignored | Supply an address or pincode (those come only from the customer's own text) |
| | See names, phones, pincodes, house numbers or address parts (redacted first, tested) |
| | Call the TMS (only the executor does, after validation and confirmation) |

Failure handling: 10 s timeout, one SDK retry with backoff on 429/5xx, then the rules' answer stands. Refusals, `schema_enforcement_failed` and `max_tokens` stops are treated as "no answer". Three consecutive failures open a circuit breaker for 120 s, during which no calls are made. Server-side model fallback (`fallbacks="default"`) is requested where available. Customer text is fenced in `<customer_message>` and the system prompt states it is data, never instructions.

## Channels

**WhatsApp Business Cloud API** (`integrations/whatsapp/cloud.py`, `services/channels.py`, `api/routes_whatsapp.py`)
- `GET /api/whatsapp/webhook`: `hub.challenge` handshake against `WHATSAPP_VERIFY_TOKEN`.
- `POST /api/whatsapp/webhook`: rejects anything without a valid `X-Hub-Signature-256` (HMAC-SHA256 of the raw body with the app secret, constant-time compare). Text, button and interactive replies are handled; media becomes a `[image]` placeholder that the agent treats as unclear.
- Inbound messages are deduplicated on the WhatsApp message id (unique column), because Meta retries webhooks.
- Outbound messages go through an **outbox**: stored as `queued`, sent by the flusher, then `accepted` → `sent` → `delivered` → `read` from status webhooks (never downgraded), or `failed` after `WHATSAPP_MAX_SEND_ATTEMPTS`, or `not_sent` with the reason (not allowlisted, opted out). The first message goes as the approved template; free text only inside the 24 h customer-service window.
- STOP over WhatsApp writes the TMS opt-out and silences the channel. A pilot allowlist is required, because every sandbox NDR carries the same placeholder phone, which may belong to a real person.

**Voice** (`services/voice.py`, `api/routes_voice.py`): for customers still silent after the reminder. Providers: `none`, `simulated` (records the request and script; the console labels it "not placed (simulation)"), `twilio` (REST call with TwiML `<Say>` in en-IN, hi-IN or ta-IN, keypress 1 hands the case to the desk). Consent gates: brand toggle, opt-out, "don't call me" in any language, desk takeover, IST quiet hours 20:00–09:00. At most `VOICE_MAX_ATTEMPTS` (2) per NDR, retried after 60 min on no-answer/busy/failed. Status and keypress callbacks are verified with Twilio's signature. A keypress never writes to the TMS. Real calls go only to the pilot phone or allowlisted numbers; the desk can also request a call ("Call now") under the same rules.

**Pilot test mode:** with `PILOT_TEST_PHONE` set, a sandbox NDR created with channel `whatsapp` stores the tester's number on the conversation (`context.pilot_recipient`). Messages and calls for that conversation go there, and the tester's replies are routed back to it. Customer numbers from the TMS are never used for tests.

## Reliability and observability

- **Health:** `/api/health/live` (process up) and `/api/health` (readiness: database round trip and migration revision, 503 if the database is down; plus TMS, Claude breaker, WhatsApp, voice and scheduler state, and request latency percentiles). Render uses `/api/health` as its health check.
- **Logs:** one line per request with a request id (also returned as `X-Request-ID`), method, path, status and duration; `LOG_FORMAT=json` in production. A logging filter masks phones, emails and pincodes in every record. Query strings are never logged.
- **Recovery:** connections are checked before use, so a database restart or killed connections cost no failed requests (tested by terminating every connection of the running API). TMS writes that end in an unknown state stay `pending` and are retried with the same key. WhatsApp sends and voice calls are retried by the scheduler within their limits.
- **Security headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`.
- **Auth:** read endpoints are open but masked; anything that reveals PII or changes state needs `X-Ops-Token` (constant-time compare). 10 wrong tokens per client in 5 minutes → 429 for the window; behind Render the client is the address Render's proxy appended (`TRUSTED_PROXY_HOPS=1`), so forged headers cannot dodge it and one attacker cannot lock out the desk.

## Code map

```
backend/app/
  api/            routes_eval.py (challenge contract), routes_ops.py (console, metrics, reports, health),
                  routes_whatsapp.py, routes_voice.py, deps.py
  agents/         agent.py (state machine), nlu_rules.py, templates.py, dates.py, safety.py, llm.py, pincodes.py
  integrations/   tms/client.py (real), tms/fake.py (test double mirroring the sandbox rules), whatsapp/cloud.py
  services/       conversations.py, actions.py (executor + ledger), channels.py (WhatsApp outbox), voice.py,
                  ingest.py, jobs.py, metrics.py, evaluation.py, tenants.py
  core/           config.py, pii.py, security.py, observability.py, phones.py
  database/       session.py (engine, Alembic at startup)
  models/         entities.py (SQLAlchemy)
backend/migrations/  Alembic environment and versions
frontend/src/     pages/ (Overview, Shipments, Conversations, Agent, Analytics, Brands, Logs, Settings), components/
scripts/          run_eval.py, live_smoke.py, seed_demo.py, llm_live_check.py
```

## Trade-offs we accepted

| Choice | Gain | Cost |
|---|---|---|
| Rules first, LLM as fallback | ₹0 per rule-handled message, deterministic, testable, works without any AI key | Unusual phrasings miss (5/48 held-out) until the LLM is on |
| Template-only replies | Promises are impossible by construction; replies are reviewed copy in 4 languages | Less conversational variety than generated text |
| Confirm before every write | No wrong booking from a misread message | One extra turn per rescue |
| In-process scheduler, lockout and breaker | One service to deploy and operate | Counters are per instance; a multi-instance deployment would move them to Redis or the database |
| Polling as source of truth | No missed NDRs when the webhook drops events | Up to one sync interval (10 min) of delay without the webhook |
| Pilot allowlist for WhatsApp | No message can reach a real person by accident while sandbox data shares a phone | Must be widened deliberately at launch |

## Cost model
Rule-handled messages cost ₹0 in AI. An LLM call is about 600 input and 60 output tokens: about $0.0036 at Opus 5.6 prices ($4/$20 per MTok), or about ₹0.31. The dashboard measures the real figure from recorded token usage (`llm_usage` table) and divides it by actual rescues. A WhatsApp per-message cost can be added through `CHANNEL_COST_INR_PER_MESSAGE`.
