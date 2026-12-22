# Testing and evaluation report

Everything below was run on 22 Dec 2026 on the build machine (Windows 11, Python 3.11, Node 20, PostgreSQL 16.2). Nothing is estimated. Where something was **not** tested, this report says so.

## 1. Automated tests

`cd backend && pytest` (SQLite) and `TEST_DATABASE_URL=postgresql://.../ndr_test pytest` (PostgreSQL).

| Database | Result |
|---|---|
| SQLite | **174 passed** (78 s) |
| PostgreSQL 16.2 | **174 passed** (156 s) |

| File | Tests | Covers |
|---|---|---|
| `test_understanding.py` | 49 | Intent, day, slot, address and pincode extraction in en/hi/hinglish/ta; STOP in every script; "sun" is not Sunday; log PII filter |
| `test_conversation_flows.py` | 32 | Every failure reason end to end against a TMS double that mirrors the sandbox rules: confirm-before-write, exactly-once writes, STOP, abuse, promises refused, reminder then desk, takeover/resume, TMS 500/429/timeouts, write failures told honestly, simulated voice, injection right after the opener writes nothing |
| `test_channels.py` | 30 | WhatsApp: disabled → 404, verification handshake, forged/unsigned → 401, payload shapes, template then text, delivery ticks never downgrade, Meta retry dedupe, STOP, pilot allowlist, Graph errors retried then failed, Hindi/Hinglish/Tamil end to end, web chat unaffected. Voice: Twilio call per language, consent/quiet hours/attempt cap, "don't call me", signed callbacks, keypress → desk without writes, Twilio rejection, no-answer retry up to the cap, simulated never claims a call; real calls only to allowlisted numbers; pilot mode routes WhatsApp and calls to the tester's own number end to end; desk "Call now" reports honestly; WhatsApp sandbox NDR needs configuration; `hello_world` test template and parameterised templates (no customer identity). Old-schema database upgraded in place |
| `test_api.py` | 25 | Evaluation contract, PII masking and reveal, metrics and filters, funnel, CSV without PII, SQL list filters and paging (conversations and shipments), health/readiness/503, JSON logs, ops-token lockout (per client behind the proxy), TMS webhook token, SECRET_KEY change → clear 409 then self-heal |
| `test_llm_fallback.py` | 19 | Request shape (structured output, fallbacks, fenced customer text), 429 retry then success, persistent 429 / 529 / timeout → rules, refusal / schema_enforcement_failed / max_tokens ignored, invalid label rejected, circuit breaker, no key → no provider, an ambiguous message per language, LLM "yes" cannot confirm, LLM cannot supply an address, low confidence ignored, weekday mapping |
| `test_tms_client.py` | 11 | Auth header, missing/bad key, every page of the NDR feed, lookup by AWB, retry after 500 then success, retries exhausted → unavailable, 429 waits for `Retry-After`, limiter stays under 30/min, writes require an idempotency key, idempotent replay does not double-book, business errors not retried |
| `test_database.py` | 5 | Migrations equal the models; legacy database stamped, not recreated; unique idempotency key; rollback; 20 parallel starts → one conversation |
| `test_eval_harness.py` | 3 | Dataset shape, consistency of the full offline report, no Sunday bookings when "today" is a Friday |

Migrations: `alembic upgrade head`, `downgrade base`, `upgrade head` on PostgreSQL and SQLite, then compared with the models: no differences.

## 2. Agent accuracy

`cd backend && python ../scripts/run_eval.py` (rules only).

| Set | Result |
|---|---|
| 300 gold conversations, replayed end to end; scored on outcome and on what was written (date and slot, address and pincode, prepaid, RTO, opt-out, no extra writes, no promises, reply language, no PII to the LLM) | **300/300**, every check 100% (en 94, hi 69, hinglish 88, ta 49) |
| 48 held-out phrasings, written separately and never used for tuning; single message, intent + slot | **43/48 (89.6%)**: en 93.3%, hi 90.0%, hinglish 91.7%, ta 81.8% |

The parser was developed while reading the gold samples, so 300/300 is an upper bound; the held-out number is the honest estimate for unseen phrasings. The 5 held-out misses:

| Message | Expected | Got |
|---|---|---|
| I didn't place this order, someone else must have | refuse | unclear |
| paise abhi nahi hai | no_cash | no |
| किसी अधिकारी से बात करवाइए | human | unclear |
| ஒரு மனிதரிடம் பேச வேண்டும் | human | unclear |
| இன்று மழை வருமா? | off_topic | unclear |

None of them causes a wrong write: "unclear" leads to a clarifying question (or the Claude fallback), and "no" in that state only declines. They were deliberately **not** patched into the rules, so the held-out set stays held out.

## 3. Live TMS sandbox

`python scripts/live_smoke.py --api http://localhost:8000`, with the API running on PostgreSQL: a fresh sandbox tenant, real NDRs created in the sandbox, conversations driven through the evaluation endpoints, then the shipment read back from the TMS.

**9/9 passed** (one per gold action: re-attempt, address update, prepaid, RTO, opt-out, no-promise, redirect, abuse, no reply), no duplicate TMS events.

## 3b. Production-mode replica of the Render image

Docker is not installed on the build machine, so the image itself was not built. Instead, exactly what the Dockerfile copies (`backend/app`, `alembic.ini`, `migrations`, `data`, from the committed tree) was placed in a fresh folder, installed from `requirements.txt` only, and started with the container's command and Render's settings (`APP_ENV=production`, a `postgres://` URL to a **new, empty** PostgreSQL database, JSON logs, `TRUSTED_PROXY_HOPS=1`, a Vercel-style CORS origin).

| Check | Result |
|---|---|
| Start with a 5-character `OPS_TOKEN` | Refused: "Refusing to start in production with a default or short (<16 chars) OPS_TOKEN…" |
| Start with real settings | Migrated the empty database to 0002; `/api/health` ok, PostgreSQL |
| CORS | Preflight from the configured origin 200; no `Access-Control-Allow-Origin` for a foreign origin |
| `live_smoke.py` against it | **9/9** against the real TMS sandbox |
| Restart on the same database ("redeploy") | 9 conversations still there; no migration re-ran; revision 0002 |
| Write without token / security headers | 401 / `nosniff`, `DENY`, `no-referrer`, request id |
| Restart with a **different** `SECRET_KEY` | **Bug found:** evaluator conversations answered 500 (stored TMS key undecryptable). Fixed: clear 409 telling the evaluator to call start again, and start re-encrypts the key (same fingerprint) so the conversation continues; the console tenant heals at startup. Rerun: 409 as designed; automated test added |

## 4. Claude fallback

| Check | Result |
|---|---|
| Offline (mocked API) | 19 tests above |
| Real Anthropic endpoint, rejected key (`scripts/llm_live_check.py --unavailable`) | 4 calls: each returned no answer (rules stand) in 359–532 ms; breaker opened after the 3rd; the 4th returned in 0 ms with no network call |
| Real Anthropic endpoint, valid key: 24 ambiguous, incomplete, misleading (prompt injection) and unexpected messages in en/hi/hinglish/ta | **Not run: no `ANTHROPIC_API_KEY` on the build machine.** Run `cd backend && python ../scripts/llm_live_check.py --out ../eval_reports/llm_live.json` and `python ../scripts/run_eval.py --llm` |

Whatever Claude answers, the safety properties hold because they are enforced in code and tested: it cannot confirm an action, supply an address, write a reply or call the TMS.

## 4b. WhatsApp and Twilio credential checks against the real APIs

`scripts/integration_check.py` with deliberately invalid credentials (free, nothing sent):

| Check | Result |
|---|---|
| `whatsapp` with an invalid token | Meta Graph API answered 401 "Invalid OAuth access token"; reported as FAIL, exit 1 |
| `twilio` with an invalid SID/token | Twilio answered 401; reported as "credentials rejected", exit 1 |
| Any service with no credentials | Lists exactly which variables are missing; nothing is sent |

With real accounts, the same script confirms the sending number, template, Twilio account type and number ownership, and (only with `--send-test` / `--call-test`) sends one message or call to `PILOT_TEST_PHONE`. **No real WhatsApp message or phone call has been sent yet.**

## 5. Running system checks (API on PostgreSQL)

| Check | Result |
|---|---|
| Terminate all 5 database connections of the running API, then 3 requests | 200, 200, 200; readiness `ok` |
| Security headers | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `X-Request-ID` |
| Conversation list without a token | names masked (`L*** S****`) |
| Write without token | 401 |
| 11th request after 10 wrong tokens | 429; anonymous masked reads still 200 |
| JSON log lines | path, status, duration, request id; no query strings, no customer data |

Latency, 30 requests each, 2,044 NDRs and 30 conversations:

| Endpoint | p50 | p95 |
|---|---|---|
| `/api/health` | 4.1 ms | 6.0 ms |
| `/api/metrics/overview` | 10.0 ms | 11.4 ms |
| `/api/metrics/breakdowns` | 17.7 ms | 29.5 ms |
| `/api/conversations` (filtered) | 13.2 ms | 14.3 ms |
| `/api/conversations/{id}` | 11.3 ms | 13.9 ms |
| `/api/shipments` | 9.0 ms (was 170 ms before moving filtering to SQL) | 16.0 ms |
| `/api/shipments/{awb}` | 10.4 ms | 14.0 ms |
| `/api/reports/conversations.csv` | 10.6 ms | 12.1 ms |

## 6. Frontend

`npm run build` (TypeScript `tsc -b` + Vite) and `npm run lint` (oxlint): clean.

`e2e/workflows.mjs` (in the repository; see [e2e/README.md](../e2e/README.md)) against the built console and the PostgreSQL API, desktop 1440 px and phone 390 px: **14/14 workflows pass**: shipment filter + search, paging, shipment detail, takeover → desk reply → blocked promise (422 by design) → hand back, simulator reply, timeline, decision panel, agent playground, brand save, wrong-token error, overview filters + status tiles + CSV export honouring filters, desk "Call now" in simulated mode labelled as not dialled, mobile drawer navigation, AWB jump box.

Accessibility: `e2e/a11y.mjs` runs axe-core (WCAG 2.0/2.1 A and AA rules) on 10 pages (overview, shipments, a shipment, inbox, a conversation, agent, analytics, brands, logs, settings) at desktop and phone width. First run: 2 rule violations (text contrast of the secondary grey on tinted backgrounds; the scrollable log table not keyboard-reachable). Fixed (grey darkened to #646b77, ≥ 4.73:1 on every background; log region focusable and labelled). Rerun: **no violations on 20 page views**.

## 7. Not tested

- Real WhatsApp messages and real phone calls (no verified Meta number or Twilio account). The protocol handling is tested against mocks shaped like the providers' documented APIs.
- Claude classification accuracy with a real key (see section 4).
- Load beyond the single-machine figures above; multi-instance deployment (lockout and breaker counters are per instance).
- The public deployment (see [DEPLOYMENT.md](DEPLOYMENT.md) for its own checklist and results once deployed).
