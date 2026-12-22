# Discovery notes: Dellivery NDR rescue pilot

Sources: client brief, kick-off transcript, the 2,000-event NDR feed, 300 labelled conversations, and the live TMS sandbox (probed on 22 Dec 2026). Facts marked **[probed]** were checked against the sandbox, not assumed.

## The problem in numbers
- 18% of COD shipments fail the first attempt. The 40-person desk reaches about 35% of these customers, usually too late. Each RTO costs the brand ₹150–200.
- Pilot goals (4 weeks): RTO 31% → < 24%, re-attempt success > 70%, median time to resolve < 2 h, cost per rescue ≤ ₹10.
- Feed mix (2,000 events, all COD): not reachable 757 · address issue 462 · asked for later 270 · refused 266 · COD not ready 245. Preferred language: Hindi 675, English 452, Tamil 260, unknown 613.

## What each stakeholder actually needs
| Who | Need | How the build answers it |
|---|---|---|
| Ritu (ops head) | Rescue count, cost per rescue, every conversation visible | Overview KPIs, AI cost per rescue, inbox with takeover |
| Fatima (desk lead) | Hinglish, Hindi script and Tamil; end abuse politely; one reminder then the desk | 4-language parser and templates; abuse → polite close; silence → one reminder → hand-off |
| Karan (TMS) | No double-booking, respect 30 req/min, survive 500s, poll because webhooks drop | Idempotency key on every write plus our own ledger; sliding-window limiter; backoff; poller plus webhook |
| Legal | No phone numbers or addresses in third-party AI logs; STOP is final | Redaction before any LLM call (tested); opt-out written to the TMS and kept locally; suppression check before every send |
| Brands | No refunds, discounts or free delivery | The LLM never writes replies; templates only; an outgoing-text guard in 4 languages also blocks desk replies |

## Rules that shaped the design
1. **Never double-book.** **[probed]** Without an `Idempotency-Key` the sandbox applies a duplicate write twice. With one, it replays the first response (`idempotent-replay: true`) even if the body differs. So the key is derived from (tenant, AWB, NDR id, action, canonical payload) and stored before the call.
2. **Validate before writing.** **[probed]** Dates must fall from today to today+3, no Sunday (`BAD_DATE`). Slots are morning, afternoon or evening only (`BAD_SLOT`). Pincodes must be 6 digits (`BAD_PINCODE`) and serviceable (`NOT_SERVICEABLE`; `GET /v1/pincodes/{pin}` returns valid and serviceable). Only prepaid conversion is supported (`BAD_MODE`).
3. **The TMS will accept things it shouldn't.** **[probed]** It allows a re-attempt after an RTO is confirmed, so we block that locally. After opt-out, writes return `409 OPTED_OUT`.
4. **Confirm, then write, then reply.** The customer must say yes to a summary of the exact change. The success message is sent only after a 2xx from the TMS. On failure the customer is told honestly and the desk takes over; the same key is retried later.
5. **Unreliable sandbox.** 500s are retried with jittered exponential backoff. 429 honours `Retry-After`. Our own limiter keeps each key at or below 30 requests per 60 s.

## Ambiguities and the calls we made
- **Eval contract.** The pack gives no request or response schema beyond the challenge text. We implemented the endpoints exactly as specified, and also return `state` and `outcome` as additional fields.
- **"Today to 3 days ahead"** includes today **[probed]**. The agent offers the next plain future days, because a same-day retry right after a failure rarely works. Today is still accepted if the customer asks for it.
- **Opt-out scope.** STOP is per customer (phone) on the console. Sandbox-created NDRs all share one placeholder phone **[probed]**, so evaluator and simulator conversations opt out per shipment. Otherwise one STOP would silence unrelated test cases.
- **Address city.** Customers rarely restate the city. We keep the shipment's city when only the line, landmark and pincode change. Known gap: a pincode from another city is written with the old city name.
- **"I never ordered this."** Per Ritu: don't argue. We ask once to confirm the return, and only on yes write RTO. A change of mind ("deliver tomorrow instead") cancels the RTO proposal.

## Measuring honestly
- 300 gold conversations replayed end to end against an in-memory TMS that enforces the same rules: **300/300**. The parser was built while reading these samples, so this is an upper bound, not a forecast.
- A held-out set of 48 phrasings, written separately and not used for tuning, scored **42/48 (87.5%) on its first run** (Tamil 72.7%). One miss was a safety issue (a Tamil opt-out read as refusal) and was fixed afterwards, giving 43/48. The other misses fall back to a clarifying question or to the LLM.
- Live sandbox smoke run, with a fresh tenant per run: one conversation per gold action, TMS state verified after each, no duplicate events.

## Open questions for Dellivery
1. The WhatsApp provider and number (the pilot console simulates the channel).
2. Should a cross-city pincode trigger a city question or a desk review?
3. Retention period for conversation transcripts.
