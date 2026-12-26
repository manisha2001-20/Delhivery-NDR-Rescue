# API reference

Base URL: the Render service (for example `https://ndr-rescue-api.onrender.com`) or `http://localhost:8000`.
Interactive schema: `GET /docs` (Swagger UI) and `GET /openapi.json`, generated from the code.

**Auth.** Endpoints marked 🔒 need `Authorization: Bearer <token>` from `POST /api/auth/login`, or, while `LEGACY_DESK_TOKEN` is on, the shared `X-Ops-Token: <OPS_TOKEN>`. 401 without it, 403 if the role lacks the right (agent for most; supervisor for return to origin, sync, sandbox NDRs, brands and evaluation runs). On reads it unmasks customer data, except for the role viewer. Which reads are open without it depends on `PUBLIC_DASHBOARD` ([SECURITY.md](SECURITY.md)). Ten wrong attempts from one client within 5 minutes give 429 for the rest of the window.
**Every response** carries `X-Request-ID` (sent back if you supply one), which also appears in the server log line for the request.
**Errors** are JSON: `{"detail": "..."}`.

## Evaluation contract (challenge)

### `POST /api/eval/conversations`
```json
{"awb": "DLVS0EFD1D58", "tms_api_key": "tms_..."}
```
Creates (or returns, if it already exists for this AWB and key) a conversation, reads the shipment and NDR live from the TMS with the given key, and returns the opening message in the customer's language.
```json
{"conversation_id": "65283957....9f1c...", "messages": [{"text": "Namaste ..."}], "state": "WAITING_FOR_CUSTOMER", "outcome": null}
```
`conversation_id` is opaque: the conversation's id, a dot, and a random secret. Send it back unchanged. The messages call carries no key, so this id is what proves the caller started the conversation. The bare id shown in the console is refused (404), as is any id of a desk conversation. A key the TMS rejects (401) leaves nothing stored.

Limits: anonymous clients get 300 reads, 120 writes and, counted separately, 600 evaluation messages per minute each (`READ_RATE_LIMIT_PER_MINUTE`, `WRITE_RATE_LIMIT_PER_MINUTE`, `EVAL_MESSAGE_RATE_LIMIT_PER_MINUTE`). Over the limit the answer is 429 with `Retry-After`. Requests with the desk token, health checks and the signed webhooks are not limited.
Errors: 401 TMS rejected the key, 404 AWB not found or no open NDR, 503 TMS unavailable after retries, 422 malformed body.

### `POST /api/eval/conversations/{conversation_id}/messages`
```json
{"messages": [{"text": "kal shaam ko bhej do"}]}
```
Each text is processed in order. An empty list means the customer stayed silent (first time: one reminder; second time: hand-off to the desk). The response is returned only after any TMS write has completed or failed.
```json
{
  "messages": [{"text": "Confirm kar lein: kal (Budhvar 23 Dec) shaam ko ... Sahi hai?"}],
  "state": "AWAITING_CONFIRMATION",
  "outcome": null,
  "decisions": [{"intent": "reattempt", "language": "hinglish", "confidence": 0.9, "understood_by": "rules",
                 "action": "schedule_reattempt", "action_status": "awaiting_confirmation", "requires_confirmation": true,
                 "extracted_information": {"date": "2026-12-23", "slot": "evening"}, "next_state": "AWAITING_CONFIRMATION",
                 "reason": "...", "customer_reply": "Confirm kar lein: ..."}]
}
```
States: `WAITING_FOR_CUSTOMER`, `COLLECTING_SLOT`, `COLLECTING_ADDRESS`, `VALIDATING_PINCODE`, `AWAITING_CONFIRMATION`, `PROCESSING_ACTION`, `RESOLVED`, `RTO_CONFIRMED`, `HUMAN_HANDOFF`, `OPTED_OUT`, `CLOSED`.
Outcomes: `reattempt`, `address_update`, `prepaid`, `rto`, `opt_out`, `no_promise`, `redirect`, `close_politely` (abuse), `no_reply`, or `null` while open.
`action_status` is `executed` (the TMS confirmed), `failed:<code>`, `awaiting_confirmation`, `done` (hand-off) or `none`; `understood_by` is `rules` or `llm`.

## Health
| Endpoint | Purpose |
|---|---|
| `GET /api/health/live` | Liveness: 200 while the process runs |
| `GET /api/health` | Readiness: database round trip + migration revision (503 if down), and state of TMS config, Claude circuit breaker, WhatsApp, voice provider, scheduler; request count, 5xx count, p50/p95 latency |
| `GET /api/config` | Public runtime configuration (no secrets) |
| `POST /api/auth/check` 🔒 | 200 if the token or session is right |
| `POST /api/auth/login` | `{"username","password"}` → `{"token","expires_at","ends_at","staff"}`; 401 for every refusal |
| `GET /api/auth/me`, `POST /api/auth/refresh`, `POST /api/auth/logout?everywhere=`, `POST /api/auth/password` | The session of the caller: who, a new token, end, change password |
| `GET, POST /api/staff`, `PUT /api/staff/{id}`, `POST /api/staff/{id}/reset-password`, `POST /api/staff/{id}/sign-out` | Accounts (admin). A temporary password is returned once |
| `GET /api/audit?who=&page=` | Audit log (supervisor). Append-only |
| `POST /api/privacy/erase` `{"awb","apply"}`, `POST /api/privacy/retention` `{"apply"}` | Erase one customer, or everything past the period (admin). Without `apply` nothing changes. The answer to an erasure lists the customer's other parcels |

## Metrics and reports
All take the same optional filters: `days` (look-back window), `brand`, `language` (`en`, `hi`, `hinglish`, `ta`), `channel` (`web`, `whatsapp`), `source` (`eval`, `live`, `simulator`, `seed`…).

| Endpoint | Returns |
|---|---|
| `GET /api/metrics/overview` | NDRs (all follow the filters, also `scope`), not contacted, automatic contact on/off, conversations by source, contacted, rescued, RTO, opted out, hand-offs, pending/escalated/resolved, rescue rate, median and mean minutes to resolve, RTO cost avoided, AI cost per rescue, LLM-handled messages. Without `scope` or `source` only conversations with customers; `simulation`, `evaluation` and `demo` by name; `all`: everything but demo records. The breakdowns and the CSV reports of conversations, brands, languages and reasons follow the same rule |
| `GET /api/metrics/breakdowns` | Daily series, funnel, outcomes, reasons, per-language and per-brand rescue rate and median time, resolution-time buckets, escalation reasons, WhatsApp delivery statuses, voice-call statuses, filter options |
| `GET /api/reports/conversations.csv` | One row per conversation: AWB, brand, reason, language, channel, state, outcome, status group, times. **No customer identity** |
| `GET /api/reports/{brands\|languages\|reasons}.csv` | Aggregates per dimension |
| `GET /api/eval/runs/{id}/results.csv` | Per-sample results of an evaluation run |

## Shipments and conversations
| Endpoint | Notes |
|---|---|
| `GET /api/shipments` | Filters `search` (AWB or NDR id), `reason`, `status`, `language`, `brand`, `state` (incl. `NOT_CONTACTED`), `source`, `origin`, `workflow`, `scope`; `sort` (`newest`, or `priority`: later attempts first, then the oldest); `page`, `page_size` ≤ 200. Filtering and paging run in SQL. Each row has `eligible`, `workflow`, `next_action`, `blocked_by`, `latest_action`, the latest `customer_message` and `agent_message` (masked) and the latest `writeback` |
| `GET /api/shipments/{awb}` | Shipment, NDRs, conversations, timeline, and `workflow`: status, next action, prepared first message, why contact is blocked, limits. Reading sends nothing. Masked unless 🔒 |
| `POST /api/shipments/{awb}/refresh` 🔒 | Re-read from the TMS |
| `POST /api/shipments/{awb}/conversation` 🔒 | Start the agent for this shipment. An existing conversation is returned, not doubled. 409 with the reason if the customer opted out, the TMS has closed the NDR, or the record is a demo |
| `POST /api/shipments/{awb}/simulation` 🔒 | Open the customer chat as a simulation: real agent, TMS sandbox, no customer. One per NDR. 409 if the TMS is not the sandbox, or if the NDR may not be contacted or has another conversation. Then `POST /api/conversations/{id}/simulate/customer` |
| `GET /api/workflow/summary` | Shipments matched to an NDR, connected, without a conversation, eligible; counts per workflow status, demo coverage (`coverage`: eligible NDRs with a linked simulation, in percent, and why others are not eligible), conversations and TMS write-backs (succeeded, failed, pending) for `operational`, `simulation` and `evaluation`; link problems (each should be 0) |
| `GET /api/data/summary` | NDR events by source, shipments, conversations by scope, evaluation scenarios, dataset events imported |
| `GET /api/eval/scenarios` | The gold scenarios from their file; filters `language`, `action`, `reason`, `search`; paging |
| `GET /api/reports/shipments.csv` | The shipment list with its filters, without personal data |
| `GET /api/conversations` | Filters `scope` (`operational`, `simulation`, `evaluation`, `demo`; without it everything but demo records), `group` (`pending`, `escalated`, `resolved`), `state`, `mode`, `language`, `source`, `brand`, `reason`, `channel`, `days`, `search`; paging. Records with source `demo` are read-only: every write answers 409 |
| `GET /api/conversations/{id}` | Messages with decisions and delivery status, timeline, pending action, voice calls; masked unless 🔒 |
| `POST /api/conversations/{id}/takeover` 🔒 | Pause the AI; the desk replies. This, resume, operator-message, actions and voice-call answer 409 while a colleague owns the conversation, unless you are a supervisor. `GET` shows the desk `owner` and `owner_is_you` |
| `POST /api/conversations/{id}/resume` 🔒 | Hand back to the AI. If the customer wrote during the takeover and nobody answered, the AI answers one waiting message (`replies`). A "yes" from that time confirms nothing |
| `POST /api/conversations/{id}/operator-message` 🔒 | `{"text": "..."}`; 422 if it promises a refund, discount or free delivery; sent over WhatsApp when that is the channel |
| `POST /api/conversations/{id}/actions` 🔒 | `{"action": "reattempt"\|"address_update"\|"prepaid"\|"rto", "payload": {...}}`; validated and idempotent like the agent's own writes |
| `POST /api/conversations/{id}/simulate/customer` 🔒 | `{"text": "..."}`: reply as the customer (demo) |
| `POST /api/conversations/{id}/simulate/silence` 🔒 | Customer stays silent (demo) |
| `POST /api/conversations/{id}/voice-call` 🔒 | Desk asks for a call now. Consent, quiet hours, attempt cap and the pilot allowlist apply; returns `status`, `error` and `placed` (false for simulated or blocked calls) |

## Operations
| Endpoint | Notes |
|---|---|
| `POST /api/sync` 🔒 | Poll the TMS NDR feed now. New customers are contacted only if `AUTO_CONTACT_NEW_NDRS` is on; `contact_new=false` imports only, nothing in the request can switch contact on |
| `GET /api/sync/status` | Last run, result, error |
| `POST /api/webhooks/tms?token=...` | TMS NDR webhook (token = `TMS_WEBHOOK_TOKEN`); upserts are idempotent |
| `POST /api/sandbox/ndr` 🔒 | `{"reason_code", "language", "channel": "web"\|"whatsapp"}`: create a real NDR in the TMS sandbox and start the conversation. `whatsapp` (pilot test mode) needs the WhatsApp settings and `PILOT_TEST_PHONE`, and delivers to that number only |
| `GET /api/brands`, `PUT /api/brands/{id}` 🔒 | Tone, languages, allowed actions, greeting, sign-off, voice-call toggle (greeting/sign-off are checked for promises). They apply from the next message. An action that is off is refused for the desk too (422). A customer writing in a language the brand does not support is understood and answered in English, or in the brand's first language if English is off |
| `GET /api/logs` | TMS call log (`limit`, `errors_only`), keys removed. Needs a supervisor |
| `POST /api/agent/understand` | `{"text": "..."}`: what the parser understands, without side effects |
| `GET /api/eval/runs`, `POST /api/eval/runs` 🔒, `GET /api/eval/runs/{id}` | Offline evaluation against the 300 labelled conversations (`use_llm=true` to include Claude). One run at a time: a second `POST` returns the run under way. `interrupted`: the server restarted before the run ended, and there are no results. On a Friday or Saturday about 84% is expected: some samples mean a Sunday, when nothing is delivered |

## Provider webhooks
| Endpoint | Security |
|---|---|
| `GET /api/whatsapp/webhook` | Meta verification handshake: `hub.mode=subscribe`, `hub.verify_token`, `hub.challenge`. 404 when WhatsApp is not configured |
| `POST /api/whatsapp/webhook` | Requires a valid `X-Hub-Signature-256` (HMAC-SHA256 of the raw body with `WHATSAPP_APP_SECRET`), else 401. Handles messages and delivery statuses; duplicate message ids are ignored |
| `POST /api/voice/status?call=<id>` | Twilio status callback; requires a valid `X-Twilio-Signature`, else 401 |
| `POST /api/voice/gather?call=<id>` | Twilio keypress callback; `1` hands the case to the desk (no TMS write) |

## Limits and refusals

A body over 1 MB (webhooks: 4 MB) is refused with 413, a NUL byte in the address with 400, and a value out of range with 422. A 422 names the field and the reason, never the submitted value. Without the desk token, names, phones, street, landmark, pincode (`411***`), pay links (`[LINK]`) and staff names are masked, also in remarks, errors and the API log.

A write the TMS has not confirmed is repeated with the same key only while the customer's yes still stands. If the customer writes anything but another yes, or the desk takes over, it is not sent again: the TMS is asked once whether it had arrived, the timeline gets `WRITE_WITHDRAWN`, and the desk has the case.
