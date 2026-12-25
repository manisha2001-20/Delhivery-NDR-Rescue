# Discovery: Dellivery NDR rescue pilot

Sources: client brief, kick-off transcript, the 2,000-event NDR feed, 300 labelled conversations, and the live TMS sandbox. **[probed]** marks facts checked against the sandbox on 22 Dec 2026.

## 1. Target users
| User | Need |
|---|---|
| COD customers whose delivery failed (north India Hinglish, UP/Bihar Hindi script, Tamil Nadu Tamil) | A quick, polite way to fix the delivery in their own language |
| NDR desk, 40 agents (Fatima) | See every conversation; take over angry, confused or silent cases; no spreadsheet calling |
| Ops head (Ritu) | Rescues, RTO rate, time to resolve, cost per rescue |
| Brands | No unapproved promises; their tone and the actions they allow |
| TMS team (Karan) | No double-booked re-attempts; respect for 30 req/min; resilience to 500s |

## 2. Current workflow
The courier marks an NDR in the TMS. The desk exports it to a spreadsheet and phones customers. Only about 35% are reached, usually after the shipment is already marked for return. The outcome is keyed into the TMS by hand, if at all.

## 3. Business problem
18% of COD shipments fail the first attempt. Each RTO costs the brand ₹150–200 in two-way freight, and brands are leaving over RTO rates (31% on pilot brands). The fixable causes dominate the feed: not reachable 757, address issue 462, asked for later 270, COD not ready 245. Only 266 of the 2,000 are outright refusals.

## 4. Proposed AI solution
A chat agent contacts every NDR within minutes, in the customer's language. It offers the right fix for the failure reason: a new slot (today to +3, no Sunday), a corrected address (with the pincode checked against the TMS), online payment instead of cash, or a confirmed return. It writes the result to the TMS exactly once, and replies only after the TMS confirms. An ops console shows every conversation, its timeline and the metrics, and lets the desk take over at any point.

**Why mostly rules and not an LLM:** the 300 labelled conversations show 9 outcomes and 5 reasons. A deterministic 4-language parser handles them for ₹0, and Claude is a fallback for unclear messages, seeing redacted text only. Replies come only from approved templates, so promises the brand never approved are impossible.

## 5–7. Success metrics
| Metric | Baseline | Pilot target (4 weeks) | Where it is measured |
|---|---|---|---|
| RTO rate, pilot brands | 31% | **< 24%** | TMS; console: RTO confirmed vs rescued |
| Re-attempt success | n/a | **> 70%** | delivered after a scheduled re-attempt (needs TMS delivery events) |
| Customers reached | ~35% | **100% contacted within 30 min** | console: contacted / total NDR |
| Median time to resolve | days | **< 2 h** | console |
| AI cost per rescued shipment | n/a | **≤ ₹10** | console: recorded LLM tokens ÷ rescues |
| Business value | | at 1,000 NDRs/day, each extra 10% rescued saves ₹15–20k/day in RTO freight | |

## 8. Scope (built)
TMS polling and webhook intake; a conversation agent for all 5 failure reasons in English, Hindi, Hinglish and Tamil; slot, address with pincode validation, prepaid and RTO write-backs with idempotency; one reminder, then the desk; STOP opt-out; abuse handling; human takeover and resume; a shipment timeline; a filterable dashboard with CSV reports; brand settings; an evaluation harness; PostgreSQL with migrations; health checks and structured logs. Integrations built and tested against mocks, off until credentials are configured: WhatsApp Business Cloud API, Twilio voice calls (simulated mode available), Claude fallback.

## 9. Non-scope
Operating a live WhatsApp Business number or telephony account during the challenge (needs Meta business verification, an approved template and a Twilio account; the code is ready and the console says clearly when a channel is simulated); refunds, discounts and any pricing change; changing courier routing; customer identity verification beyond the TMS record; payment collection itself (the TMS sends the link).

## 10. Risks and mitigations
| Risk | Mitigation |
|---|---|
| Double-booked re-attempt (couriers penalised) | **[probed]** Without an `Idempotency-Key` the sandbox applies duplicates twice. We derive a key from (tenant, AWB, NDR, action, payload) and store it before the call; replays return the first result |
| Sandbox 500s, 429s, 30 req/min | Jittered exponential backoff; 429 honours `Retry-After`; a per-key sliding-window limiter; outcome-unknown writes are retried later with the same key, and the customer is told honestly in the meantime |
| Invalid writes | **[probed]** `BAD_DATE` (outside today..+3), `SUNDAY`, `BAD_SLOT`, `BAD_PINCODE`, `NOT_SERVICEABLE`, `BAD_MODE`. Everything is validated before the write |
| The TMS accepts a re-attempt after RTO **[probed]** | Local guard on terminal statuses |
| Promises (a 10% discount was billed to us last year) | Template-only replies, plus an outgoing guard in 4 languages, also on desk replies |
| Legal: PII to third-party AI; STOP | Redaction before any LLM call (tested); opt-out written to the TMS and kept locally; suppression before every send |
| Misunderstood messages | Confirm-before-write; unclear ×3 → desk; Claude fallback for unclear text. Fresh phrasings: 145/160 mixed, 190/240 and 168/240 mostly answers to a proposal, no false consent; a write needs a clear yes, alone or with a known reason for exactly that action (0 of 360 sealed trick messages got through) |
| Wrong city when only the pincode changes | The city is derived from metro pincode prefixes; otherwise the shipment's city is kept |
| Webhook drops events | Polling is the source of truth; upserts are idempotent |

## Calls we made on ambiguities
- "Today to 3 days ahead" includes today **[probed]**. The agent suggests the next days, but accepts today if asked.
- STOP is per phone on the console. Sandbox-created NDRs share one placeholder phone **[probed]**, so evaluator and simulator conversations opt out per shipment.
- "I never ordered this": don't argue (Ritu). Confirm once, then write RTO. A change of mind cancels it.

## Additional risks found while building
| Risk | Mitigation |
|---|---|
| Every sandbox NDR carries the same placeholder phone **[probed]**, which may belong to a real person | WhatsApp sends only to an explicit pilot allowlist; voice calls are simulated unless Twilio is configured |
| Behind Render's proxy all clients share one address, so a brute-force lockout could lock out the whole desk | The lockout and rate limits key on the visitor address Cloudflare reports (`CF-Connecting-IP`), which a client cannot forge |
| "sun" read as Sunday ("when the sun goes down", Hinglish "sun bhai" = "listen") | Bare "sun" no longer means Sunday; tested in every language |
| A wrong LLM answer causing an action | The LLM can only relabel intent; its "yes" never confirms; it cannot supply an address; low-confidence answers are ignored |
