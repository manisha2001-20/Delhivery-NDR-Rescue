# TMS sandbox: observed behaviour

Probed against `https://d2fx6o52qv8n2b.cloudfront.net` on 2026-12-22. `/openapi.json` returns 401, and the docs page gives no response shapes, so everything below was observed directly. `backend/app/integrations/tms/fake.py` mirrors these rules for tests.

| Call | Notes |
|---|---|
| `POST /v1/sandbox/tenants` | `{tenant_id, api_key, ndr_events: 2000}`, each with its own AWB/NDR prefix |
| `GET /v1/ndr?status=open&page=&per_page=` | `{data, page, per_page, total, next_page}`. `per_page` is capped at 50. `?awb=` filters and adds `status` to each record |
| `GET /v1/shipments/{awb}` | `status, next_attempt, address, payment_mode, payment_link, opted_out, timeline[{at,event,detail}]` |
| `GET /v1/pincodes/{pin}` | `{pincode, valid, serviceable}`. `41102` → invalid; `999999` → valid but not serviceable |
| `POST /v1/shipments/{awb}/reattempt` `{date, slot, note}` | status → `REATTEMPT_SCHEDULED`. `422 BAD_DATE` (outside today..+3), `422 SUNDAY` (no deliveries on Sunday; probed again on 25 Dec 2026), `422 BAD_SLOT` |
| `POST /v1/shipments/{awb}/address` `{line1, landmark, city, pincode}` | status unchanged (`NDR`); timeline `ADDRESS_UPDATED`. `422 BAD_PINCODE`, `422 NOT_SERVICEABLE` |
| `POST /v1/shipments/{awb}/payment-mode` `{mode: "prepaid"}` | `payment_mode: PREPAID_PENDING`, `payment_link`. `422 BAD_MODE` for anything else |
| `POST /v1/shipments/{awb}/rto` `{reason}` | status → `RTO_CONFIRMED`. **A later re-attempt is still accepted**, so we guard locally |
| `POST /v1/shipments/{awb}/opt-out` | `opted_out: true`; every later write returns `409 OPTED_OUT` |
| `POST /v1/webhooks` `{url}` | echoes `{url}`. Deliveries are unreliable per the TMS team, so we also poll |
| `POST /v1/sandbox/ndr` | creates a fresh NDR. All share one placeholder phone and address |

- **Errors:** `{"error": {"code", "message"}}`, with 401 `UNAUTHORIZED` and 404 `NOT_FOUND`.
- **Idempotency:** writes with the same `Idempotency-Key` return the first response with header `idempotent-replay: true`, even when the body differs. Without a key, duplicates are applied twice.
- **Rate limiting:** 30 requests/min per key. 429 carries `Retry-After`.
