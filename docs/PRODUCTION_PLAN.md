# Production plans: the 4 write workflows, and pilot measurement

Neither plan has been run in production. Each needs the owner's explicit approval first.

## A. Running the 4 write workflows on production

### What production holds today (read on 23 Dec 2026, anonymously)
- 9 conversations, all created by the evaluator smoke test (`source = eval`), none belonging to a real customer. This plan does **not** touch them: they are the evidence for the 9/9 live smoke run. (Before 23 Dec the browser script's write mode would have taken over one of them. It now creates and uses its own conversation.)
- 2,031 shipments from the TMS sandbox feed; brands with no greeting or sign-off; voice `simulated`; Claude off; automatic contact off; background jobs on.

### The steps, with the exact rows each one changes
One command runs all of them: `e2e/workflows.mjs` in write mode. It creates its own sandbox NDR (step 0) and does every other step on that one conversation; it never opens an existing conversation. The same sequence runs over HTTP in `test_the_production_execution_plan_step_by_step` (`backend/tests/test_write_workflows.py`), which asserts the row counts below.

| Step | What the run does | Rows added (app database) | TMS |
|---|---|---|---|
| 0 | Create a sandbox NDR: reason "Customer not reachable", English, web chat, name "Pilot Check" | 1 shipment, 1 NDR event, 0 or 1 customer (the sandbox's placeholder customer is reused when it exists), 1 conversation (`source = simulator`), 1 message (the opener), 1 timeline event, about 2 API-log rows (more if the sandbox retries) | **1 new sandbox NDR** on the console's sandbox tenant (`POST /v1/sandbox/ndr`). The sandbox has no delete, so it stays as a test NDR |
| 1 | Take over. Try the desk reply "We will give you a 10% discount" (refused: 422, nothing stored). Send "Hello, this is the NDR desk checking the console." Hand back to the AI | 1 message, 3 timeline events (takeover, desk message, resume) | none |
| 2 | Simulator: the customer writes "tomorrow evening" (not "yes") | 2 messages (the customer's text and the confirmation question), 1 timeline event; state → Awaiting confirmation | none: nothing is booked without "yes" |
| 3 | Brand Settings → Bewakoof → greeting "Pilot check" → Save; then the original greeting → Save; the run checks that all six settings equal the originals | 0 rows; Bewakoof's `updated_at` changes | none |
| 4 | Details → Call now (simulated), twice; a third request is refused (409, 2 per NDR) | 2 voice calls (`provider = simulated`, `status = simulated`, nothing dialled), 2 timeline events | none |
| 5 | Take over again: the test conversation stays with the desk | 1 timeline event; mode → human | none |

**Total:** 1 shipment, 1 NDR event, 0–1 customer, 1 conversation, 4 messages, 8 timeline events, 2 voice calls and about 2 API-log rows, all on one new test conversation. Measured on the isolated stack (23 Dec): exactly these changes, and 0 of the 19 existing conversations and the Bewakoof settings changed.

Step 5 keeps the footprint fixed. Background jobs run in production, and they skip conversations the desk owns. Without step 5, the job would add a reminder about 2 hours later (web chat, sent to nobody). The test shows the job acts when step 5 is skipped and adds nothing after it.

Nothing reaches a real person: the channel is web chat, voice is simulated, and the sandbox NDR's phone is the sandbox placeholder.

### How to run it (after approval, and after deploying this version)
In your own terminal, so the token never appears in chat:
```
cd e2e
read -rs -p "OPS_TOKEN: " OPS_TOKEN && export OPS_TOKEN     # Git Bash: typed without echo, kept out of history
BASE=https://ndr-rescue-console.vercel.app API=https://ndr-rescue-api.onrender.com node workflows.mjs shots_prod_write
unset OPS_TOKEN
```
The run also makes one deliberate wrong-token attempt (1 of the 10 the lockout allows), and reads everything else.

### Before
1. `python scripts/deploy_check.py --api https://ndr-rescue-api.onrender.com --web https://ndr-rescue-console.vercel.app --snapshot before.json` (records the counts).
2. Note Bewakoof's current settings (Brand Settings page) to restore in step 3.

### After
1. `python scripts/deploy_check.py ... --compare before.json`: the 9 evaluator conversations are unchanged.
2. Shipments are 2,032 (one more); conversations are 10.
3. Bewakoof's settings equal the notes from step 2.

### Rollback
- Steps 1 and 5 are reversible in the console (take over / hand back).
- Step 3 restores itself, and the run fails loudly if any setting differs afterwards. Then set the noted values again in Brand Settings.
- Messages, timeline events, API logs and the voice-call record are an audit trail and are kept. Deleting them would need a direct database change, which this plan does not include.
- The sandbox NDR cannot be deleted through the TMS API; it is a sandbox record, not a customer.

## B. Pilot measurement plan (the brief's 4-week targets)

`GET /api/metrics/business` and the console's Overview → Pilot targets compute every figure from live and WhatsApp conversations only. Evaluator and simulator traffic is excluded. A figure without data shows NOT YET MEASURABLE, never a number.

### What must be true before the pilot starts
| Need | Why | Today |
|---|---|---|
| Real customers reachable: WhatsApp live (section 2 of [INTEGRATIONS_SETUP.md](INTEGRATIONS_SETUP.md)) and `AUTO_CONTACT_NEW_NDRS=true` | Without contact there is no conversation to measure | WhatsApp not configured; auto-contact off |
| `attempted_at` on every NDR in the TMS feed | Contact within 30 min is measured from the failed attempt | Present in the sandbox feed |
| The TMS reports the final status of a shipment (`DELIVERED` or `RTO_CONFIRMED`) on `GET /v1/shipments/{awb}` | Re-attempt success, delivery success and RTO rate need final statuses. A read-only job re-reads booked shipments (10 per run) | **Missing:** the sandbox never reports `DELIVERED`. The production TMS must expose it (or a delivery webhook) |
| Background jobs on (`ENABLE_BACKGROUND_JOBS=true`) | Polling, reminders and the outcome re-read | On |

### Each figure
| Figure | Target | Computed as | Data source |
|---|---|---|---|
| Contact within 30 min | every NDR | first message sent − `attempted_at`, ≤ 30 min | NDR feed + messages |
| Re-attempt success | > 70 % | delivered ÷ (delivered + failed), failed = RTO or a new NDR for the same shipment after the booking | TMS shipment status after the booking |
| RTO rate | < 24 % (baseline 31 %) | RTO ÷ shipments with a final status | TMS final statuses |
| Delivery success | none set | delivered ÷ shipments with a final status | TMS final statuses |
| Median time to resolve | < 2 h | conversation start → resolution, for rescues and RTOs | conversations |
| Response rate | none set | contacted customers who replied ÷ contacted | messages |
| Re-attempt and rescue conversion | none set | booked re-attempts (or any rescue) ÷ contacted | TMS-confirmed actions |

**Caveat on the RTO baseline:** the brief's 31 % is over all COD shipments of the pilot brands. The NDR feed only contains failed deliveries, so the app's RTO rate is the rate among NDR shipments. Comparing it with the 31 % needs the brands' total COD volume from the TMS or the brands.

### Running it
1. Week 0: record the baseline (RTO rate and re-attempt success for the 4 weeks before the pilot, from the TMS or brand reports).
2. Weekly: `GET /api/metrics/business?days=7`, and the same per brand (`&brand=...`) and language. Save the JSON; it carries `n` for every figure.
3. Sample size: to know re-attempt success within ±5 points at 95 % confidence, about 320 decided re-attempts are needed. Report a figure with its `n`, and treat small `n` as indicative only.
4. After 4 weeks, compare with the targets and the baseline. Report NOT YET MEASURABLE for any figure that still has no data, and name the missing source.

The measurement is tested in `backend/tests/test_business_metrics.py` against hand counts, including the MET / NOT MET boundaries.
