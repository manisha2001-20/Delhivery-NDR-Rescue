# Architecture

## System

```mermaid
flowchart LR
  subgraph Customer
    C[Customer on chat]
  end
  subgraph Evaluator
    E[Challenge evaluator]
  end
  subgraph API[FastAPI backend]
    EV[/api/eval/*/]
    OPS[/api/* console/]
    CS[Conversation service<br/>locks, suppression, timeline]
    AG[NdrAgent<br/>state machine]
    NLU[Rule NLU<br/>en / hi / hinglish / ta]
    LLM[LLM fallback<br/>redacted text only]
    TPL[Approved templates<br/>+ outgoing guard]
    EX[TmsExecutor<br/>validate, idempotency ledger]
    TC[TmsClient<br/>rate limit, retry, backoff]
    JOB[Scheduler<br/>sync, reminders, retries]
  end
  DB[(Postgres / SQLite)]
  TMS[Delhivery TMS sandbox]
  CL[Claude API]
  UI[React ops console]

  E --> EV --> CS
  C -. simulator .-> OPS
  UI --> OPS --> CS
  CS --> AG --> NLU
  AG -- unclear only --> LLM --> CL
  AG --> TPL
  AG --> EX --> TC --> TMS
  JOB --> TC
  JOB --> CS
  CS --> DB
  EX --> DB
  TC --> DB
```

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

## Code map

```
backend/app/
  api/            routes_eval.py (challenge contract), routes_ops.py (console), deps.py
  agents/         agent.py (state machine), nlu_rules.py, templates.py, dates.py, safety.py, llm.py
  integrations/tms/ client.py (real), fake.py (test double mirroring the sandbox rules)
  services/       conversations.py, actions.py (executor + ledger), ingest.py, jobs.py, metrics.py, evaluation.py, tenants.py
  core/           config.py, pii.py, security.py
  models/         entities.py (SQLAlchemy)
frontend/src/     pages/ (Overview, Shipments, Conversations, Agent, Analytics, Brands, Logs, Settings), components/
scripts/          run_eval.py, live_smoke.py, seed_demo.py
```

## Cost model
Rule-handled messages cost ₹0 in AI. An LLM call is about 600 input and 60 output tokens: about $0.0036 at Opus 5.6 prices ($4/$20 per MTok), or about ₹0.31. The dashboard measures the real figure from recorded token usage (`llm_usage` table) and divides it by actual rescues. A WhatsApp per-message cost can be added through `CHANNEL_COST_INR_PER_MESSAGE`.
