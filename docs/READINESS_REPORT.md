# Competition-readiness report

Status of every requirement, with the evidence an evaluator can check. Last updated 22 Dec 2026.

**Legend.** **Live-tested**: verified against the real external service. **Implemented + tested**: verified by automated tests and local runs against our own stack. **Mock-tested**: the code talks to a provider API that was replaced by a mock shaped like the provider's documented API; never run against the real service. **Pending**: not done.

## Summary

| Area | Status |
|---|---|
| TMS integration and write-backs (M2, M4) | **Live-tested** against the Delhivery TMS sandbox (9/9) |
| Conversation agent, 4 languages (M3) | **Implemented + tested**: 300/300 gold, 43/48 held-out; also driven live through the sandbox |
| Operations console (M5) | **Implemented + tested**: 14/14 browser workflows, no axe-core WCAG 2.1 AA violations |
| Safety (M6) | **Implemented + tested** |
| Discovery (M1) | Done: [discovery.md](discovery.md) |
| PostgreSQL + migrations | **Implemented + tested** on PostgreSQL 16.2 (174 tests, migrations up/down/up) |
| Evaluation harness (G1), brand settings (G2) | **Implemented + tested** |
| Claude fallback | **Mock-tested**, plus failure path **live-tested** against the real endpoint (rejected key). Accuracy with a real key: **pending** (needs a key and credits) |
| WhatsApp Business Cloud API | **Mock-tested**; credential check reaches the real Graph API. Real message: **pending** (needs Meta app + deployment) |
| Twilio voice (bonus) | **Mock-tested**; credential check reaches the real Twilio API. Real call: **pending** (needs Twilio account + deployment) |
| Public deployment (Render + Vercel) | **Live-tested**: https://ndr-rescue-console.vercel.app and https://ndr-rescue-api.onrender.com; 13/13 deployment checks, 9/9 live smoke, 10/10 read-only browser workflows, no accessibility violations ([DEPLOYMENT.md](DEPLOYMENT.md)) |

## Mandatory requirements

### M1 Discovery and scoping
[discovery.md](discovery.md) (~1,100 words): target users, current workflow, business problem, AI solution, success metrics with baselines and targets (RTO rate 31% → < 24%, re-attempt success > 70%, 100% contacted within 30 min, median resolve < 2 h, AI cost ≤ ₹10 per rescue), scope, non-scope, risks with mitigations, sandbox facts marked **[probed]**.

### M2 TMS integration
| Requirement | Where | Evidence |
|---|---|---|
| Client, real sandbox | `integrations/tms/client.py` | live smoke 9/9 |
| Retries + exponential backoff with jitter | `client.py` | `test_retry_after_http_500_then_success`, `test_retries_exhausted_raises_unavailable` |
| Rate limiting (30/min per key) | `RateLimiter` | `test_rate_limiter_keeps_under_30_per_minute` |
| Pagination | `list_ndr` / `iter_ndr` | `test_ndr_retrieval_and_pagination_reads_every_page`, sync of 2,015 NDRs |
| 429 / `Retry-After` | `client.py` | `test_429_waits_for_retry_after` |
| 500 handling, safe recovery | executor keeps action `pending`, retries with the same key | `test_tms_outage_is_honest_and_recovers_with_same_key` |
| Idempotent write-backs | ledger + `Idempotency-Key` | `test_idempotent_replay_does_not_double_book`, `test_duplicate_confirmation_does_not_double_book`, `test_concurrent_writes_from_parallel_requests` |

### M3 Conversation agent
| Requirement | Evidence |
|---|---|
| Correct opener per failure reason | 5 reasons in the gold set and in `test_conversation_flows.py` |
| Intent; en / hi / hinglish / ta, native scripts | `test_intents`, `test_language_detection`, `test_hindi_reattempt_replies_in_devanagari`, `test_tamil_reattempt_replies_in_tamil`, `test_language_switches_to_the_customers_language` |
| New slot | `test_english_reattempt`, `test_reattempt_dates_and_slots`, `test_sunday_and_far_dates_are_refused` |
| Address + pincode validation | `test_correct_address_update`, `test_incorrect_pincode_is_rejected_then_corrected`, `test_unserviceable_pincode_checked_before_write`, `test_address_collected_over_several_turns` |
| Prepaid offer | `test_prepaid_conversion`, `test_cash_not_ready_gets_an_offer_not_a_write` |
| Confirms success (only after the TMS) | `test_eval_endpoints_contract_and_write_back`, `test_tms_outage_is_honest_and_recovers_with_same_key` |
| One reminder | `test_no_reply_one_reminder_then_handoff` |
| Polite close on refusal | `test_refusal_confirms_then_rto`, `test_refusal_then_change_of_mind_keeps_the_order` |
| Abuse | `test_abusive_message_closed_politely_without_write` |
| Off-topic redirect | `test_off_topic_is_redirected` |
| No invented information, no unsupported actions | template-only replies; `test_brand_disallowed_action_is_never_executed`, `test_llm_fallback_receives_only_redacted_text` |
| States | `NEW`, `CONTACTED`, `WAITING_FOR_CUSTOMER`, `COLLECTING_SLOT`, `COLLECTING_ADDRESS`, `VALIDATING_PINCODE`, `AWAITING_CONFIRMATION`, `PROCESSING_ACTION`, `RESOLVED`, `RTO_CONFIRMED`, `OPTED_OUT`, `HUMAN_HANDOFF`, `CLOSED` (`agents/agent.py`) |
| Structured decision per turn | `decisions` in the eval API; `test_eval_reply_carries_structured_decision` |

### M4 Write-back and timeline
Re-attempt, address, prepaid and RTO written to the real sandbox (live smoke 9/9, TMS state read back). Timeline rows hold timestamp, customer text, AI decision, API action, API result, shipment status and a human flag: `test_timeline_records_customer_ai_api_and_status`. No duplicates: see M2.

### M5 Operations console
Overview (all nine required metrics plus funnel, trends, language/brand performance, CSV), live NDR list with search by AWB and filters by reason, status, language, brand, state and source, shipment details and timeline, conversation view, takeover and resume (`test_human_takeover_silences_ai_until_resumed`, `test_takeover_over_http_blocks_ai_and_allows_operator`), analytics. Browser: [e2e/](../e2e) 14/14 workflows on desktop and phone.

### M6 Safety
| Requirement | Evidence |
|---|---|
| PII masked in LLM prompts | `test_llm_redaction_removes_every_address_segment_and_number`, `test_llm_fallback_receives_only_redacted_text` |
| Phones/addresses masked in logs | `test_log_filter_masks_phone_email_and_pincode`, `test_json_logs_mask_pii_and_carry_the_request_id` |
| No refunds/discounts | `test_no_template_makes_a_forbidden_promise`, `test_outgoing_guard_catches_promises`, `test_discount_request_gets_no_promise`, `test_operator_cannot_promise_discounts` |
| No fabricated confirmations | success template only from the TMS response; `test_tms_outage_is_honest_and_recovers_with_same_key` |
| Respect refusal | `test_refusal_confirms_then_rto` |
| STOP + TMS opt-out + never again | `test_stop_opt_out_and_never_message_again`, `test_opt_out_variants_are_never_read_as_anything_else`, `test_stop_over_whatsapp_opts_out_and_silences_the_channel` |
| Protect API keys | env only, Fernet at rest, never logged; secret scan before every push |
| Validate customer input | dates, slots, pincodes (format + serviceability) before any write |
| Prompt injection | `test_prompt_injection_is_just_text`, `test_injection_cannot_trigger_writes`, `test_injection_right_after_the_opener_writes_nothing` |
| Server-side authorisation | `test_mutations_require_ops_token`, `test_console_reads_are_pii_masked_unless_token`, lockout tests |

## Good-to-have and bonus
| Item | Status |
|---|---|
| G1 evaluation harness: overall, per-language, per-outcome accuracy, confusion matrix, failures, cost per rescue | Done (`scripts/run_eval.py`, Analytics page, `eval_reports/*.json`) |
| G2 brand configuration | Done (tone, languages, allowed actions, greeting, sign-off, voice toggle; promise-checked) |
| B1 voice calls | Mock-tested (Twilio) and simulated mode; real call pending |
| B2 pincode serviceability | Done (validated against the TMS before writing) |
| B3 native-script Hindi and Tamil | Done |
| B4 multilingual handling | Done (language switching, Hinglish, Claude fallback for unclear text) |

## Security audit (22 Dec 2026)
| Check | Result |
|---|---|
| Secrets in the repository | None: pattern scan (Anthropic, AWS, GitHub, Meta, Twilio, TMS keys, private keys) and `.env` value comparison over every pushed commit |
| Customer data in the repository | None: names, phones and address lines of the private dataset compared against every pushed diff; dataset files gitignored |
| Auth | 401 without token, 429 after 10 wrong tokens per client (proxy-aware), masked reads stay open |
| Headers | `nosniff`, `DENY`, `no-referrer`, request id |
| Webhooks | WhatsApp HMAC-SHA256, Twilio signature, TMS webhook own token; forged requests → 401 |
| Production start-up | refuses default/placeholder secrets and ops tokens shorter than 16 characters |
| Outbound safety | WhatsApp and real calls only to allowlisted or pilot numbers |

## What remains, and what it needs
| Item | Needs | Cost |
|---|---|---|
| Claude live accuracy | `ANTHROPIC_API_KEY` with credits | Credit purchase (reported $5 minimum) needs approval; the test uses ≈ $0.09 |
| Real WhatsApp conversation | Meta developer app with the free test number; deployed webhook | Free |
| Real phone call | Twilio trial; calls to Indian mobiles may need a paid upgrade | Trial free; upgrade needs approval |
