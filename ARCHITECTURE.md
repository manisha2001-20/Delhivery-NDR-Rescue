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
    MW[Middleware<br/>request id, JSON log, security headers,<br/>stats, per-client rate limits]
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
| **PII masked in the console by default** | Names, phones and address lines are masked unless the server has checked a staff session or the shared `X-Ops-Token`. Logs pass through a PII filter. |

## Data model

PostgreSQL in production, SQLite for local runs and tests; the schema is owned by Alembic (`backend/migrations/versions/0001_initial_schema.py`, `0002_channels_delivery_status_voice_calls.py`, `0003_staff_accounts_audit_erasure.py`, `0004_audit_log_append_only.py`) and checked against the models by a test.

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

Concurrency: a per-conversation lock serialises messages for one customer; the idempotency ledger plus the TMS `Idempotency-Key` make a repeated "yes", a retried request or a restarted worker safe; 20 parallel starts for one AWB produce one conversation (tested on PostgreSQL). Migrations take a PostgreSQL advisory lock, so two instances starting together cannot race. A voice call attempt is reserved under a lock (per process, plus a row lock on the shipment across instances) and committed before Twilio is asked, so simultaneous requests cannot exceed 2 calls per NDR (4 at once on PostgreSQL place exactly 2).

## Multilingual processing

1. **Script and language detection.** Devanagari → Hindi, Tamil script → Tamil, Roman text with Hindi function words (`kal`, `shaam`, `bhej`, `haan`, `nahi`…) → Hinglish, otherwise English. The conversation keeps the customer's language; every reply template exists in all four.
2. **Normalisation.** Unicode NFC normalisation and lower-casing; spelling variants live in the lexicons themselves (`sham`/`shaam`, `parso`/`parson`/`parsu`, `परसों`/`परसो`).
3. **Extraction with per-language lexicons** (`agents/nlu_rules.py`): intent keywords, relative days (`kal`, `parso`, `நாளை`, `कल`), weekdays, slots (`subah`, `शाम`, `மாலை`), pincodes, address segments, STOP words in every script, abuse lists. Ambiguous words are handled explicitly: Hindi `kal` is "tomorrow" in a scheduling context; bare English "sun" is not Sunday ("when the sun goes down", Hinglish "sun bhai" = "listen").
   Intents that people word in endless ways (refusing an order they did not place, having no money, asking for a person, off-topic questions, STOP) are described by their parts instead of by phrases (`agents/intent_patterns.py`; reasons such as "bought it elsewhere" in `agents/intent_ideas.py`): a negation bound to an ordering verb or a money word, a talking verb aimed at a person, a topic inside a question. A pattern stays within one clause and limits the words allowed in between, so "I have not received my order" is not a refusal and "it is raining, come tomorrow" is a booking. The same file decides what counts as consent: a TMS write needs a clear yes made of agreement words ("yes please", "haan kar do", "yes, cancel it"), and `agents/consent.py` also allows a remark that supports exactly the proposed action ("yes, I'll be home" for a delivery, not for a return). `agents/clauses.py` reads a longer answer clause by clause: the yes must stand alone in its clause, and nothing after it may negate, delay, question or change it. A return ends the order, so it also needs the action named or a fitting reason; a slot or payment link can still be changed. The same file recognises when the proposed action itself is turned down ("don't send it" after a return was proposed) and which of two offers is chosen. A yes that is negated, doubted, conditional, asked about, or has any other words left over ("ok but not that address", "haan bol raha hoon") is asked again, and naming the action ("cancel kar do") is not enough without a yes. A discount or refund question drops the open proposal, because the reply asks a new question that an "ok" would answer. Informal spelling is resolved before matching (`agents/spelling.py`), but never towards a yes-word, and addresses are stored as typed.
   **Consent** (`agents/consent.py`, `agents/clauses.py`) is an allow-list: a write needs a clear yes to exactly the proposed action, and every clause after the yes must be a known reason for that action ("yes, I'll be home" for a delivery) or a courtesy. Anything else, small talk included, is asked again, because a list of dangerous words cannot foresee sarcasm or indirect conditions.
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

**Voice** (`services/voice.py`, `api/routes_voice.py`): for customers still silent after the reminder. Providers: `none`, `simulated` (records the request and script; the console labels it "not placed (simulation)"), `twilio` (REST call with TwiML `<Say>` in en-IN, hi-IN or ta-IN, keypress 1 hands the case to the desk). Consent gates: brand toggle, opt-out, "don't call me" in any language, desk takeover, IST quiet hours 20:00–09:00. At most `VOICE_MAX_ATTEMPTS` (2) per NDR, retried after 60 min on no-answer/busy/failed. Status and keypress callbacks are verified with Twilio's signature. Twilio signatures carry no timestamp, so replays are made harmless instead: a live status only moves forward (queued → initiated → ringing → in-progress), a final status is final, and a keypress counts once per call. A keypress never writes to the TMS. Real calls go only to the pilot phone or allowlisted numbers; the desk can also request a call ("Call now") under the same rules.

**Pilot test mode:** with `PILOT_TEST_PHONE` set, a sandbox NDR created with channel `whatsapp` stores the tester's number on the conversation (`context.pilot_recipient`). Messages and calls for that conversation go there, and the tester's replies are routed back to it. Customer numbers from the TMS are never used for tests.

## Reliability and observability

- **Health:** `/api/health/live` (process up) and `/api/health` (readiness: database round trip and migration revision, 503 if the database is down; plus TMS, Claude breaker, WhatsApp, voice and scheduler state, and request latency percentiles). Render uses `/api/health` as its health check.
- **Logs:** one line per request with a request id (also returned as `X-Request-ID`), method, path, status and duration; `LOG_FORMAT=json` in production. A logging filter masks phones, emails and pincodes in every record. Query strings are never logged.
- **Recovery:** connections are checked before use, so a database restart or killed connections cost no failed requests (tested by terminating every connection of the running API). TMS writes that end in an unknown state stay `pending` and are retried with the same key. WhatsApp sends and voice calls are retried by the scheduler within their limits.
- **Security headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`.
- **Evaluation API isolation:** the evaluation contract has no key on the messages call, so the conversation id is the credential. The API hands out `<id>.<secret>`, where the secret is random, stored with the conversation and returned by no other endpoint (it is also masked in logs). The bare id that the masked console lists is refused (404), as are desk conversations; starting one on an NDR the desk handles gives 409. A key the TMS rejects leaves no tenant row behind.
- **Rate limits:** anonymous clients get 300 reads, 120 writes and 600 evaluation messages per minute each (sliding window, per process). Evaluation messages have their own larger budget because each needs its conversation's secret, and a harness running many conversations in parallel must not be refused half-way. Over the limit: 429 with `Retry-After`. Not limited: the desk token, `/api/health*`, and the signed Meta, Twilio and TMS webhooks. The console polls every 10–15 s, and the browser suite peaked at 135 reads in a minute.
- **Exports:** CSV cells that a spreadsheet would run as a formula (`=`, `+`, `-`, `@`) are written as text.
- **Pilot targets:** `/api/metrics/business` reports contact within 30 min, re-attempt success, RTO rate, delivery success, median time to resolve and conversion/response rates from live and WhatsApp conversations only. A figure without source data is NOT_YET_MEASURABLE, never a number. The scheduler re-reads booked shipments from the TMS (10 per run) so a reported delivery reaches the figures.
- **Auth:** personal accounts with roles, short sessions that can be ended, and an audit log written before each action; the shared `X-Ops-Token` works until it is switched off. What a visitor may read is an explicit list and depends on `PUBLIC_DASHBOARD`: [docs/SECURITY.md](docs/SECURITY.md). 10 wrong tokens per client in 5 minutes → 429 for the window; the client is identified as described next.
- **Client identity** (`core/security.py`, used by the lockout and the rate limits): Render puts every service behind Cloudflare and its own proxies, so the right-hand `X-Forwarded-For` entries are proxies shared by all visitors; keying on them could put everyone in one bucket. On Render the app uses `CF-Connecting-IP`, which Cloudflare sets and a client cannot supply (a forged one is refused with 403, checked against the public API). An IPv6 client counts as its /64 network. Elsewhere `TRUSTED_PROXY_HOPS=n` takes the n-th `X-Forwarded-For` entry from the right, and with neither the socket address is used.

## Code map

```
backend/app/
  api/            routes_eval.py (challenge contract), routes_ops.py (console, metrics, reports, health),
                  routes_whatsapp.py, routes_voice.py, deps.py
  agents/         agent.py (state machine), nlu_rules.py, intent_patterns.py, intent_ideas.py, spelling.py, templates.py, dates.py, safety.py, llm.py, pincodes.py
  integrations/   tms/client.py (real), tms/fake.py (test double mirroring the sandbox rules), whatsapp/cloud.py
  services/       conversations.py, actions.py (executor + ledger), channels.py (WhatsApp outbox), voice.py,
                  ingest.py, jobs.py, metrics.py, business.py (pilot targets), evaluation.py, tenants.py
  core/           config.py, pii.py, security.py, observability.py, phones.py, text.py (control characters),
                  ratelimit.py (per-client limits)
  database/       session.py (engine, Alembic at startup)
  models/         entities.py (SQLAlchemy)
backend/migrations/  Alembic environment and versions
frontend/src/     pages/ (Overview, Shipments, Conversations, Agent, Analytics, Brands, Logs, Settings), components/
scripts/          run_eval.py, live_smoke.py, seed_demo.py, llm_live_check.py, integration_check.py, deploy_check.py
e2e/              workflows.mjs (browser workflows, READ_ONLY=1 for production), a11y.mjs (axe)
```

## Trade-offs we accepted

| Choice | Gain | Cost |
|---|---|---|
| Rules first, LLM as fallback | ₹0 per rule-handled message, deterministic, testable, works without any AI key | Unusual phrasings miss (12 of 120 in the newest fresh set, many more in harder ones) until the LLM is on |
| Template-only replies | Promises are impossible by construction; replies are reviewed copy in 4 languages | Less conversational variety than generated text |
| Confirm before every write | No wrong booking from a misread message | One extra turn per rescue |
| In-process scheduler, lockout and breaker | One service to deploy and operate | Counters are per instance; a multi-instance deployment would move them to Redis or the database |
| Polling as source of truth | No missed NDRs when the webhook drops events | Up to one sync interval (10 min) of delay without the webhook |
| Pilot allowlist for WhatsApp | No message can reach a real person by accident while sandbox data shares a phone | Must be widened deliberately at launch |

## Cost model
Rule-handled messages cost ₹0 in AI. An LLM call is about 600 input and 60 output tokens: about $0.0036 at Opus 5.6 prices ($4/$20 per MTok), or about ₹0.31. The dashboard measures the real figure from recorded token usage (`llm_usage` table) and divides it by actual rescues. A WhatsApp per-message cost can be added through `CHANNEL_COST_INR_PER_MESSAGE`.
