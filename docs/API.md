# API reference

Base URL: the Render service (for example `https://ndr-rescue-api.onrender.com`) or `http://localhost:8000`.
Interactive schema: `GET /docs` (Swagger UI) and `GET /openapi.json`, generated from the code.

**Auth.** Read endpoints are open and return masked customer data. Endpoints marked 🔒 need `X-Ops-Token: <OPS_TOKEN>`; on reads that reveal PII the token unmasks the data, on writes it is required (401 without it). Ten wrong tokens from one client within 5 minutes give 429 for the rest of the window.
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
| `POST /api/auth/check` 🔒 | 200 if the ops token is right |

## Metrics and reports
All take the same optional filters: `days` (look-back window), `brand`, `language` (`en`, `hi`, `hinglish`, `ta`), `channel` (`web`, `whatsapp`), `source` (`eval`, `live`, `simulator`, `seed`…).

| Endpoint | Returns |
|---|---|
| `GET /api/metrics/overview` | NDRs, contacted, rescued, RTO, opted out, hand-offs, pending/escalated/resolved, rescue rate, median and mean minutes to resolve, RTO cost avoided, AI cost per rescue, LLM-handled messages |
| `GET /api/metrics/breakdowns` | Daily series, funnel, outcomes, reasons, per-language and per-brand rescue rate and median time, resolution-time buckets, escalation reasons, WhatsApp delivery statuses, voice-call statuses, filter options |
| `GET /api/reports/conversations.csv` | One row per conversation: AWB, brand, reason, language, channel, state, outcome, status group, times. **No customer identity** |
| `GET /api/reports/{brands\|languages\|reasons}.csv` | Aggregates per dimension |
| `GET /api/eval/runs/{id}/results.csv` | Per-sample results of an evaluation run |

## Shipments and conversations
| Endpoint | Notes |
|---|---|
| `GET /api/shipments` | Filters `search` (AWB or NDR id), `reason`, `status`, `language`, `brand`, `state` (incl. `NOT_CONTACTED`), `source`; `page`, `page_size` ≤ 200. Filtering and paging run in SQL |
| `GET /api/shipments/{awb}` | Shipment, NDRs, conversations, timeline; masked unless 🔒 |
| `POST /api/shipments/{awb}/refresh` 🔒 | Re-read from the TMS |
| `POST /api/shipments/{awb}/conversation` 🔒 | Start the agent for this shipment |
| `GET /api/conversations` | Filters `group` (`pending`, `escalated`, `resolved`), `state`, `mode`, `language`, `source`, `brand`, `reason`, `channel`, `search`; paging |
| `GET /api/conversations/{id}` | Messages with decisions and delivery status, timeline, pending action, voice calls; masked unless 🔒 |
| `POST /api/conversations/{id}/takeover` 🔒 | Pause the AI; the desk replies |
| `POST /api/conversations/{id}/resume` 🔒 | Hand back to the AI |
| `POST /api/conversations/{id}/operator-message` 🔒 | `{"text": "..."}`; 422 if it promises a refund, discount or free delivery; sent over WhatsApp when that is the channel |
| `POST /api/conversations/{id}/actions` 🔒 | `{"action": "reattempt"\|"address_update"\|"prepaid"\|"rto", "payload": {...}}`; validated and idempotent like the agent's own writes |
| `POST /api/conversations/{id}/simulate/customer` 🔒 | `{"text": "..."}`: reply as the customer (demo) |
| `POST /api/conversations/{id}/simulate/silence` 🔒 | Customer stays silent (demo) |
| `POST /api/conversations/{id}/voice-call` 🔒 | Desk asks for a call now. Consent, quiet hours, attempt cap and the pilot allowlist apply; returns `status`, `error` and `placed` (false for simulated or blocked calls) |

## Operations
| Endpoint | Notes |
|---|---|
| `POST /api/sync` 🔒 | Poll the TMS NDR feed now (`contact_new=true` to also start conversations) |
| `GET /api/sync/status` | Last run, result, error |
| `POST /api/webhooks/tms?token=...` | TMS NDR webhook (token = `TMS_WEBHOOK_TOKEN`); upserts are idempotent |
| `POST /api/sandbox/ndr` 🔒 | `{"reason_code", "language", "channel": "web"\|"whatsapp"}`: create a real NDR in the TMS sandbox and start the conversation. `whatsapp` (pilot test mode) needs the WhatsApp settings and `PILOT_TEST_PHONE`, and delivers to that number only |
| `GET /api/brands`, `PUT /api/brands/{id}` 🔒 | Tone, languages, allowed actions, greeting, sign-off, voice-call toggle (greeting/sign-off are checked for promises) |
| `GET /api/logs` | TMS call log (`limit`, `errors_only`), keys removed |
| `POST /api/agent/understand` | `{"text": "..."}`: what the parser understands, without side effects |
| `GET /api/eval/runs`, `POST /api/eval/runs` 🔒, `GET /api/eval/runs/{id}` | Offline evaluation against the 300 labelled conversations (`use_llm=true` to include Claude) |

## Provider webhooks
| Endpoint | Security |
|---|---|
| `GET /api/whatsapp/webhook` | Meta verification handshake: `hub.mode=subscribe`, `hub.verify_token`, `hub.challenge`. 404 when WhatsApp is not configured |
| `POST /api/whatsapp/webhook` | Requires a valid `X-Hub-Signature-256` (HMAC-SHA256 of the raw body with `WHATSAPP_APP_SECRET`), else 401. Handles messages and delivery statuses; duplicate message ids are ignored |
| `POST /api/voice/status?call=<id>` | Twilio status callback; requires a valid `X-Twilio-Signature`, else 401 |
| `POST /api/voice/gather?call=<id>` | Twilio keypress callback; `1` hands the case to the desk (no TMS write) |
