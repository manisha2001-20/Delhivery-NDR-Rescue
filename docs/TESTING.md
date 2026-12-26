# Testing and evaluation report

> **Running `scripts/deploy_check.py` against a local server:** start it with `APP_ENV=production`. In development the TMS webhook takes events without a token on purpose, so the check "Unauthenticated TMS webhook is refused" fails there, and rightly so.
>
> **`scripts/live_smoke.py` on a Friday or Saturday:** some scripted customers ask for "the day after tomorrow" or "tomorrow", and the courier does not deliver on Sundays. The assistant then offers other days and books nothing, which the script counts as failed.

Everything below was run on 22–23 Dec 2026 on the build machine (Windows 11, Python 3.11, Node 20, PostgreSQL 16.2). Nothing is estimated. Where something was **not** tested, this report says so.

## 1. Automated tests

`cd backend && pytest` (SQLite) and `TEST_DATABASE_URL=postgresql://.../ndr_test pytest` (PostgreSQL). Coverage: `pytest --cov=app` (pytest-cov, in `requirements-dev.txt`).

| Database | Result | Line coverage of `app/` |
|---|---|---|
| SQLite | **10,796 passed, 0 failed, 0 skipped** (26 Dec 2026) | **96%** (6,731 statements, 290 not run) |
| PostgreSQL 18.4 (Render's default version; 10,210 on 16.2 before the last 53 tests) | **10,796 passed, 0 failed, 0 skipped** (26 Dec 2026) | not measured separately (same code paths) |

There are no skip, xfail or disabled markers; all 10,796 collected tests run (the final runs were split into 7 parallel shards, each with its own database). They are 209 hand-written behaviour tests, 300 gold-conversation tests (one per id), 2,004 dataset tests (one per NDR event plus 4 whole-dataset checks), 80 requirement tests (boundaries, STOP in every language, lost write answers, dashboard figures) and, from the completion pass on 23 Dec, 69 tests for the pilot-target metrics, integration failure handling the 4 write workflows, and later rate limits, evaluation-id secrets, client identification 501 intent-variation and generalisation tests, 249 consent tests, 83 clause tests, 950 hostile-consent tests, 380 tests for single language rules in new wordings, 59 tests for a yes that names the slot, 4,532 tests for ideas behind messages, and from the last pass on 24 Dec 465 tests for opt-outs and plain yeses with their look-alikes 17 for dashboard filters and demo records, 11 for record sources, closed NDRs and scopes, 15 for the shipment workflow (links, statuses, next action, blocks, simultaneous starts), 57 for the customer chat (every decision in four languages up to the TMS write, stop, unclear answers, outage and recovery, unconfirmed writes, masking), 19 for the demo coverage 69 for security (`test_security.py`), 38 for staff accounts, roles, sessions and the public views (`test_staff_access.py`) 10 for the backup script (`test_backup_script.py`), 94 for brand settings (`test_brand_config.py`) and 65 for masking, erasure, retention, webhook replay and database settings (`test_privacy_retention.py`) (demo coverage: every link, no second conversation or write, resume after a stop, blocked NDRs, outage, exports, dates). The requirement-to-test matrix is [TRACEABILITY.md](TRACEABILITY.md). Least-covered modules: `api/routes_ops.py` 94%, `services/jobs.py` 80% (the scheduler's sync timing and the WhatsApp/voice retry branches), `agents/agent.py` 91%. The audit on 22 Dec 2026 added `test_jobs.py` and `test_ops_endpoints.py` (16 tests) for code that had no direct test; `services/jobs.py` went from 41% to 80%, `routes_ops.py` from 74% to 89%.

| File | Tests | Covers |
|---|---|---|
| `test_round2_fixes.py` | 119 | The review of 26 Dec: STOP written during a takeover, a day without a time, a visit and an address in one message (each with its own yes), pincodes in Hindi and Tamil digits or with a gap, three wrong pincodes, "no" after a booking, a waiting message after the hand-back (a "yes" from the takeover writes nothing), five common questions. Most fail on the version before (`107f017`). The replies to all 300 sample conversations are unchanged |
| `test_stop_wordings.py` | 284 | STOP with small words around it, in four languages: 42 of the 43 wordings tried on 26 Dec, each with the AI answering, with a proposal open, during a takeover, and both; "रुको" (wait) is no STOP and no yes; look-alikes ("don't call, just message"); after a STOP no message, reminder, call, desk action, new chat or TMS write in any role |
| `test_eval_runs.py` | 5 | An evaluation run on the server: other requests are answered meanwhile, a second click joins the run, a run cut off by a restart shows as interrupted without a change to its record, a failed run shows the kind of error and no figures, the pauses change no result |
| `test_understanding.py` | 66 | Intent, day, slot, address and pincode extraction in en/hi/hinglish/ta; STOP in every script; "sun" is not Sunday; log PII filter; outgoing promise guard (discounts, free delivery, refunds in English, Hindi, Hinglish and Tamil) and honest refusals allowed |
| `test_conversation_flows.py` | 32 | Every failure reason end to end against a TMS double that mirrors the sandbox rules: confirm-before-write, exactly-once writes, STOP, abuse, promises refused, reminder then desk, takeover/resume, TMS 500/429/timeouts, write failures told honestly, simulated voice, injection right after the opener writes nothing |
| `test_m5_m6.py` | 26 | Which conversations count as customers, compared with the list, its pages, the CSV files and the database; one owner per conversation, a supervisor's rights, no takeover lost to an answer under way; STOP and the AI's writes in the audit log, which the database refuses to change; system logs for supervisors only; no internal error text |
| `test_channels.py` | 30 | WhatsApp: disabled → 404, verification handshake, forged/unsigned → 401, payload shapes, template then text, delivery ticks never downgrade, Meta retry dedupe, STOP, pilot allowlist, Graph errors retried then failed, Hindi/Hinglish/Tamil end to end, web chat unaffected. Voice: Twilio call per language, consent/quiet hours/attempt cap, "don't call me", signed callbacks, keypress → desk without writes, Twilio rejection, no-answer retry up to the cap, simulated never claims a call; real calls only to allowlisted numbers; pilot mode routes WhatsApp and calls to the tester's own number end to end; desk "Call now" reports honestly; WhatsApp sandbox NDR needs configuration; `hello_world` test template and parameterised templates (no customer identity). Old-schema database upgraded in place |
| `test_api.py` | 27 | Evaluation contract, PII masking and reveal, metrics and filters, funnel, CSV without PII, SQL list filters and paging (conversations and shipments), health/readiness/503, JSON logs, ops-token lockout (per client behind the proxy), TMS webhook token, SECRET_KEY change → clear 409 then self-heal |
| `test_llm_fallback.py` | 19 | Request shape (structured output, fallbacks, fenced customer text), 429 retry then success, persistent 429 / 529 / timeout → rules, refusal / schema_enforcement_failed / max_tokens ignored, invalid label rejected, circuit breaker, no key → no provider, an ambiguous message per language, LLM "yes" cannot confirm, LLM cannot supply an address, low confidence ignored, weekday mapping |
| `test_tms_client.py` | 11 | Auth header, missing/bad key, every page of the NDR feed, lookup by AWB, retry after 500 then success, retries exhausted → unavailable, 429 waits for `Retry-After`, limiter stays under 30/min, writes require an idempotency key, idempotent replay does not double-book, business errors not retried |
| `test_gold_scenarios.py` | 300 | Each of the 300 gold conversations through the HTTP evaluation API, graded on outcome, the exact TMS write once and nothing else, date/slot, address, payment, RTO, opt-out and silence after STOP, the promise guard, no phone echoed, reply language. A wrong gold label fails for each of the 9 outcomes (negative control) |
| `test_ndr_dataset.py` | 2,004 | Each of the 2,000 NDR events through the real sync job (every page, stored once, one conversation, the opener for its reason in the customer's language, no phone or address in the opener, masked console read); a second sync creates nothing; polling never writes |
| `test_requirements.py` | 80 | Re-attempt window for every weekday (−1…+5 days), the 3 slots, today bookable, Saturday "tomorrow" not booked on Sunday; STOP in 4 languages at the start and mid-confirmation; a re-attempt the TMS applied but whose answer was lost is booked once (fails against a TMS that ignores the key); webhook + poll + replay → one conversation; address without pincode or with an unserved one never written; dashboard figures recomputed from the database; the desk can open and take over every conversation; quiet-hour boundaries 19:59 / 20:00 / 08:59 / 09:00 IST |
| `test_ops_endpoints.py` | 14 | Desk actions over HTTP: bad date/slot/past/too far/Sunday refused before any TMS write, unsupported actions (refund, discount) refused, address update checks the pincode first, RTO and prepaid written and close the conversation, TMS outage → 503 and never marked done; sandbox NDR (web), WhatsApp sandbox refused until configured, TMS error → 502; sync trigger refuses while running; understanding probe writes nothing; offline evaluation run lifecycle, LLM run refused without a key, results CSV |
| `test_sync_contact.py` | 15 | "Sync now", the timer, scripts and the webhook obey `AUTO_CONTACT_NEW_NDRS`: off imports and contacts nobody, on contacts once; repeated and simultaneous syncs; STOP; conversations of every kind untouched |
| `test_sync_responsive.py` | 10 | The server answers while a sync runs: others get their turn after every record; a second sync, a webhook or a STOP in between; a sync cut off half-way runs again and loses nothing; only news is stored; erased customers stay erased |
| `test_jobs.py` | 4 | Background jobs: exactly one reminder after 120 min of silence, desk hand-off 240 min later, never chased again; replied, desk-owned, opted-out and evaluator conversations skipped; a failed TMS write recovered by the job exactly once; the scheduler logs a failing job and keeps running |
| `test_database.py` | 5 | Migrations equal the models; legacy database stamped, not recreated; unique idempotency key; rollback; 20 parallel starts → one conversation |
| `test_business_metrics.py` | 9 | Pilot targets against hand counts: no data → every metric NOT_YET_MEASURABLE; sandbox figures never labelled real-world; contact within 30 min per NDR (30 min exactly counts); re-attempt success from the TMS's later view (66.7 % NOT MET, then 75 % MET); the read-only refresh job (finished shipments not re-read, TMS outage survived, never writes); RTO rate needs a delivery before it is shown; response and conversion rates exclude evaluator conversations; median time to resolve against 2 h; read-only, no customer data |
| `test_integration_hardening.py` | 50 | **Mocked.** Claude: 401/403/404 stop all further calls and show the reason in `/api/health`, connection errors fall back, beta-fallback rejection retried plainly, malformed output ignored, the rules carry the conversation; key validation (placeholders, wrong format, pasted spaces and quotes, other settings). WhatsApp: invalid token fails once without retries, timeout retried and sent once, settings validated. Twilio: bad credentials and timeouts recorded as failed and never as placed, 2-call limit, `live` only with a complete https configuration, status callbacks idempotent and never going backwards, a foreign CallSid refused |
| `test_write_workflows.py` | 28 | The 4 console write workflows over HTTP on an isolated database, every table counted before and after: takeover → desk reply → hand back (exact row changes, reversible, no TMS write), repeated takeovers do not duplicate; simulated reply writes only after "yes" and never twice; brand update changes one brand and reverts exactly, 8 invalid updates change nothing; simulated call recorded twice, never dialled, refused the third time; control characters refused for desk input and cleaned from customer text |
| `test_brand_config.py` | 94 | Two brands with different settings in conversations that take turns: tone, greeting, sign-off, reply language and allowed actions stay with their brand; STOP under every setting; a change while a yes is pending; defaults of a new brand; broken values in the database; the 300 gold conversations with a formal brand; no reply offers an action that is off (16 combinations × 4 languages); the desk and the recovery job cannot carry it out either |
| `test_rate_limit.py` | 18 | On Render, visitors behind the same proxies get separate budgets and an attacker cannot lock out the desk; the Cloudflare header is ignored elsewhere; an IPv6 client counts as its /64; evaluation messages have their own budget; uvicorn's access log is masked and still formats. Per-client limits on anonymous traffic: 429 with Retry-After over budget; separate read and write budgets; the desk token, health checks and signed webhooks never limited; forged X-Forwarded-For does not help; the window slides; idle clients forgotten; CORS headers on a 429; 0 turns a limit off. The secret half of an evaluation id is masked in logs, even when it contains a phone-like digit run |
| `test_consent.py` | 249 | 406 combinations of an agreement word with something that takes it back (none is consent), 31 borderline messages, writes only and exactly once after a plain yes for all 4 kinds of proposal, no write on "ok" after a discount question or a reminder, the model cannot consent |
| `test_generalisation.py` | 256 | Chat spelling, wider wording of 7 intents and their look-alikes, 32 near-yes messages against each kind of pending write (none may write), plain agreement writes exactly once, "don't cancel", choices that refer to the previous message |
| `test_hostile_consent.py` | 950 | 600 messages that sound like a yes and are none, by three separate authors: none is consent, and every third one sent to the agent with a pending action writes nothing; the same tricks in other words; a later withdrawal beats the yes |
| `test_named_slot.py` | 59 | "Yes, tomorrow evening" is consent only when exactly that slot was proposed; another slot is proposed anew; never a yes to a return |
| `test_language_rules.py` | 380 | One test per language rule, in wordings that come from no evaluation set; every accepted full-sentence yes is also tried with 42 endings and 14 openings that must spoil it, and against the other two proposals |
| `test_clauses.py` | 83 | A yes with an explanation: over 2,000 combinations with an ending that takes it back (none confirms), reasons for another action, "don't" said to the proposed action, choosing one of two offers, opt-outs without the word stop and their look-alikes, place words in a story |
| `test_language_ideas.py` | 2,149 | The development messages (v6, v9 and v11; the known misses of v9 and v11 are listed in the file and only checked for false consent), the former unseen sets v5 and v7, opt-outs in any word order, messages that are no consent to anything, yeses to another action than the proposed one, look-alikes |
| `test_intent_variations.py` | 245 | Different wordings of refusal, no money, asking for a person and off-topic questions in 4 languages; look-alikes that must not match (not received, no problem with cash, rain as a reason, talking to a spouse); STOP wordings and near-STOPs; what the conversation does next: return only after a yes, a choice for no money, hand-over and silence, no delivery day asked after an off-topic question; negated or doubtful yes-words never write to the TMS; the sets of 48, 60 and 40 phrasings |
| `test_eval_harness.py` | 3 | Dataset shape, consistency of the full offline report, no Sunday bookings when "today" is a Friday |

Migrations: `alembic upgrade head`, `downgrade base`, `upgrade head` on PostgreSQL and SQLite, then compared with the models: no differences.

## 2. Agent accuracy

`cd backend && python ../scripts/run_eval.py` (rules only).

| Set | Result |
|---|---|
| 300 gold conversations, replayed end to end; scored on outcome and on what was written (date and slot, address and pincode, prepaid, RTO, opt-out, no extra writes, no promises, reply language, no PII to the LLM) | **300/300**, every check 100% (en 94, hi 69, hinglish 88, ta 49) |
| **Unseen, mixed messages** (v15), 160 by a separate AI author, sealed until a freeze, scored once with `scripts/score_labelled.py` (intent, slot, consent) | **145/160 (90.6%)**: en 37/40, hi 37/40, hinglish 37/40, ta 34/40; 47/51 without 109 look-alikes of earlier messages; wrong yeses 0. A second annotator who saw no labels agreed on all intents and on 70 of 72 consents. Version before this round: 143/160 |
| **Unseen, openings and answers** (v19), 240 by a separate AI author, sealed until the final freeze, scored once, not read | **190/240 (79.2%)**: en 46/60, hi 50/60, hinglish 48/60, ta 46/60; openings 47/48; **wrong yeses 0 of 96**; clear yeses recognised 59 of 96. The version before the last defect fixes: the same 190/240 |
| **Unseen, answers to a proposal** (v18), 240, scored once | **168/240 (70.0%)**; **wrong yeses 0 of 121**; clear yeses recognised 63 of 119 |
| **Unseen, hostile** near-yes messages, 160 and 200 | **0 and 0 taken as consent** |
| Everything else | see the scorecard below |

The parser was developed while reading the gold samples, so 300/300 is an upper bound. The sets of 48, 60 and 40 were unseen until 23 Dec 2026, when their misses were used to improve the parser; they are regression sets now. 

**Denominators.** Set 4 counts 37 of 60 rows: x50 to x54 shaped the consent rule, and 18 rows share at least 55% of their word sequence with an example in the rules or tests of the same round. Hits and misses were excluded alike; the list is `EXPOSED_ROWS` in `scripts/run_eval.py`. All other sets count every row.

**Independence.** One author wrote the rules and sets v1 to v5 and knows them. v6 to v18 and the hostile sets come from AI agents that got only the author brief; method and limits are in the [readiness report](READINESS_REPORT.md). Real customers could score lower.

The misses of v18 and v19 were left alone on purpose.

**v19 after its score.** 190/240 is its independent score. Later rules (opt-outs, plain yeses) were written from our own new messages, without reading v19; a rerun, of which only the total was looked at, gave 192/240 with 0 wrong yeses (before the opt-out rule was narrowed once more). A rerun is no independent result.



## Scorecard of all sets

First score: with the version of its time, before anybody had read the set. After that its misses were used to improve the rules, so the second number is a development score. No label, message or denominator was changed. All sets but `phrasings.jsonl` are private.

| Set | First score, unseen | Final version | Misses now | Kind today | Used for tuning | Author | Why the rest is missed |
|---|---|---|---|---|---|---|---|
| v1 (48) | 43/48 | 48/48 | 0 | Development | Yes | own | none |
| v2 (60) | 54/60 | 60/60 | 0 | Development | Yes | own | none |
| v3 (39, later 40) | 34/39 | 40/40 | 0 | Development | Yes | own | none |
| v4 (37 of 60) | 29/37 | 37/37 | 0 | Development | Yes | own | none |
| v5 (60) | 53/60 | 60/60 | 0 | Development | Yes | own | none |
| v6 (280) | 138/280 | 280/280 | 0 | Development | Yes | AI | none |
| v7 (60) | 45/60 | 60/60 | 0 | Development | Yes | AI | none |
| v8 (60) | 47/60 | 60/60 | 0 | Development | Yes | AI | none |
| v9 (320) | 218/320 | 319/320 | 1 | Development | Yes | AI | 1: a bare "k" is too little for a write |
| v10 (60) | 37/60 | 60/60 | 0 | Development | Yes | AI | none |
| v11 (320) | 177/320 | 318/320 | 2 | Development | Yes | AI | an "if" in the reason; a yes that ends with a laughing face |
| v12 (120) | 108/120 | 120/120 | 0 | Development | Yes | AI | none |
| v13 (120) | 109/120 | 120/120 | 0 | Development | Yes | AI | none |
| v14 (160) | 132/160 | 159/160 | 1 | Development | Yes | AI | "send it back" followed by a bare "no need" in Tamil: of the parcel or of the return? |
| v15 (160) | 145/160 | 158/160 | 2 | Development | Yes | AI | 2: a yes naming the day or time; the set does not say which slot was proposed, so the scorer cannot count it. In the agent, which knows the slot, it is consent |
| v16 (320) | 268/320 | 319/320 | 1 | Development | Yes | AI | a bare "k" |
| v17 (168, only answers to a proposal) | 109/168 | 164/168 | 4 | Development | Yes | AI | 4: the same as in v15 |
| v18 (240, only answers to a proposal) | 168/240 | 168/240 | 72 | Independent when scored; its misses were read once afterwards, not tuned on | No | AI | 56 clear yeses asked again: only the instruction without a yes, other spellings of yes, unknown reasons |
| **v19 (240: 48 openings, 192 answers)** | **190/240** | **190/240** | 50 | **Independent, never read** | **No** | AI | Not read, so that it stays independent. 37 are clear yeses that are asked again |
| Gold conversations (300) | - | 300/300 | 0 | Regression | Yes | organisers | none; an upper bound |
| Hostile 1 (240), wrong yeses | 10 | 0 | 0 | Development | Yes | AI | none |
| Hostile 2 (160), wrong yeses | 0 | 0 | 0 | Passed unseen, permanent test now | No | AI | none |
| Hostile 3 (200), wrong yeses | 0 | 0 | 0 | Passed unseen, permanent test now | No | AI | none |

**Wrong yeses.** In v5 to v19 no message was taken as consent that was labelled otherwise. The final code never saw v19 before its score; in it 96 messages are no consent, and with 0 of 96 (0 of 217 with v18) the true rate can still be up to about 3% (1.4%) (95% bound).

**Policy, not error.** One letter ("k"), an "if", or a bare "no need" after a yes is asked again. So is "cancel it" or "send the link" without a yes; only the full instruction ("please return it to the seller") counts.

## 3. Live TMS sandbox

`python scripts/live_smoke.py --api http://localhost:8000`, with the API running on PostgreSQL: a fresh sandbox tenant, real NDRs created in the sandbox, conversations driven through the evaluation endpoints, then the shipment read back from the TMS.

**36/36 passed on the final code (23 Dec)**: every gold action in every language, on four sandbox tenants. The first run, on 22 Dec: **9/9 passed** (one per gold action: re-attempt, address update, prepaid, RTO, opt-out, no-promise, redirect, abuse, no reply), no duplicate TMS events.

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

`npm run build` (TypeScript `tsc -b` + Vite) and `npm run lint` (oxlint): clean, including the test files.

Unit and component tests (`npm test`, Vitest + jsdom + Testing Library): **188 passed, 0 failed** in 11 files (25 Dec). `npm run coverage` (v8):

| Scope | Statements | Branches | Functions | Lines |
|---|---|---|---|---|
| All of `src/` | 88.28 % | 86.05 % | 83.61 % | 90.01 % |
| `src/pages` | 90 % | 85.46 % | 85.92 % | 90.98 % |
| `src/components` | 85.47 % | 83.44 % | 80 % | 86.73 % |
| `src/lib` | 88.15 % | 91.27 % | 89.18 % | 89.47 % |

The page tests (`shipments`, `conversations`, `admin`, `dashboards`, `routing`) render each page with a mocked API (`src/test/harness.tsx`): loading, empty and error states, filters and pagination, the token form (wrong token 401, lockout 429), take-over / desk reply / hand-back, a desk action refused with 401 (shown, nothing claimed), the timeline (a refused write is red, a TMS-confirmed one green), a refused promise, the simulator, a simulated call shown as not dialled, brand validation, the health panel (Twilio "ok" only when real calls can be placed), the KPI and analytics views, unknown routes and a page that crashes (contained by the error boundary). Two bugs injected on purpose (the health panel calling simulated Twilio "ok"; a simulated call toasted as placed) were each caught. Not unit-tested, with the reason: `main.tsx` (bootstrap only); the inside of recharts' SVG drawing, which jsdom cannot lay out; and layout at 390 px and 1440 px, which jsdom does not render. The browser suite below covers all three.

Earlier note (audit): `targets.test.tsx` (completion pass): the Pilot targets card says sandbox figures are not real-world, shows no number for a metric that cannot be measured and names the data it needs, and states every status in words. `format.test.ts`: labels for every backend state, reason, language and outcome, relative times, durations, rupees, class merging. `api.test.ts`: backend URL, query params dropping empty values, ops token sent only when set, GET/POST/PUT bodies, server error detail and status kept, validation lists, 401, network failure → status 0. `components.test.tsx`: the error boundary contains a crashing page, a loading button cannot be clicked, badges, spinner and error box are announced to assistive technology. Coverage (`npm run coverage`): `src/lib` 100% of lines, `components/ui.tsx` 68%; **14.5% of all frontend statements**, because the pages are exercised by the browser workflows below, not by unit tests.

`e2e/workflows.mjs` (in the repository; see [e2e/README.md](../e2e/README.md)) against the console and the PostgreSQL API, desktop 1440 px and phone 390 px: **32/32 workflows pass** (24 Dec; 17/17 on 23 Dec). With the staff accounts it took four runs: 31, one stopped by the time limit, 31, then 32. In both runs with 31 the chat had opened a parcel whose customer had already said STOP in the sandbox during an earlier run, so the agent stayed silent, as it must. `e2e/security.mjs` (sign-in, roles, audit log, public demo view): 13/13. Six of them use the customer chat on dataset NDRs, with one complete workflow per language. The write mode now follows [PRODUCTION_PLAN.md](PRODUCTION_PLAN.md) exactly: it creates one sandbox NDR and does every write on that conversation. Before and after the run: 1 shipment, 1 NDR event, 1 conversation, 4 messages, 8 timeline events, 2 voice calls and 2 API-log rows were added; 0 of the 19 existing conversations changed; the Bewakoof settings came back identical. Earlier, the write mode took over the first waiting conversation it found, which on production would have been an evaluator conversation (rerun in the audit on an isolated stack: its own PostgreSQL database and its own sandbox tenant, never production): shipment filter + search, paging, shipment detail, takeover → desk reply → blocked promise (422 by design) → hand back, simulator reply, timeline, decision panel, agent playground, brand save, wrong-token error, overview filters + status tiles + CSV export honouring filters, desk "Call now" in simulated mode labelled as not dialled with the 2-attempt limit enforced on the third call (409 by design), mobile drawer navigation, AWB jump box.

Two test defects were found and fixed in the audit; the application was correct in both cases. The CSV check read the export link before React re-rendered it (the link carried the filter 50 ms later), so it now waits up to 5 s and still fails if the filter never appears. The call check reused a conversation whose two attempts earlier runs had used, so the server rightly refused it (409); it now creates its own sandbox NDR. Calls are blocked 20:00–09:00 IST (seen in the browser at 23:40 IST: "Not called: quiet hours", no attempt used); night runs start the isolated API with `VOICE_QUIET_START_HOUR=24 VOICE_QUIET_END_HOUR=0`, and quiet hours are covered by `test_quiet_hours_consent_and_attempt_limits` and `test_no_calls_between_20_00_and_09_00_ist`.

The requirements audit found 4 backend tests that failed between 00:00 and 09:00 IST: they disabled quiet hours by setting only the start hour to 24, so the morning half still blocked their calls. They now also set the end hour to 0; no assertion changed. Rerun after midnight: 2,593 passed.

Production (`READ_ONLY=1`, no ops token, no writes): **10 pass, 7 skipped (6 write steps; the Pilot targets check, because the deployed API predates the endpoint and answers 404), 0 issues** (final pass, 23 Dec; `deploy_check.py --snapshot/--compare` around the run: conversations 9 → 9, shipments 2,031 → 2,031); conversations (id, state, mode, updated_at) and the shipment count identical before and after. `scripts/deploy_check.py`: **13/13**. axe on production: **no violations on 20 page views**.

Accessibility: `e2e/a11y.mjs` runs axe-core (WCAG 2.0/2.1 A and AA rules) on 10 pages (overview, shipments, a shipment, inbox, a conversation, agent, analytics, brands, logs, settings) at desktop and phone width. First run: 2 rule violations (text contrast of the secondary grey on tinted backgrounds; the scrollable log table not keyboard-reachable). Fixed (grey darkened to #646b77, ≥ 4.73:1 on every background; log region focusable and labelled). Rerun: **no violations on 20 page views**. The completion pass's new Pilot targets table first failed the same keyboard rule at phone width (it scrolls sideways); its region is now focusable and labelled, and the rerun has **no violations on 20 page views**.

## 6b. The 300 gold conversations on the real TMS sandbox
All 300, on 23 Dec 2026, on a separate sandbox tenant, through this app's evaluation API, each shipment read back from the sandbox: **300/300**, every outcome and language complete, no duplicate writes; the sandbox's 48 HTTP 500s and 26 HTTP 429s were all recovered by retries. Details and per-scenario rows: [TRACEABILITY.md](TRACEABILITY.md); the per-scenario rows are kept private.

## 7. Not tested

- Real WhatsApp messages and real phone calls (no verified Meta number or Twilio account). The protocol handling is tested against mocks shaped like the providers' documented APIs.
- Claude classification accuracy with a real key (see section 4).
- Load beyond the single-machine figures above; multi-instance deployment (lockout, rate-limit and breaker counters are per instance).
- The 4 write workflows against production (they would change production records; run only on the isolated stack, pending approval).
- The pilot targets on real traffic: the measurement is tested, but there is no live traffic (production has `AUTO_CONTACT_NEW_NDRS=false`), and the sandbox never reports a delivery, so re-attempt success and the RTO rate have no denominator. They show NOT YET MEASURABLE.
