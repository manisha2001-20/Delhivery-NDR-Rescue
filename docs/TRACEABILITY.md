# Requirement-to-test traceability

Requirements audit of 22–23 Dec 2026, updated 23 Dec 2026 for the completion pass (pilot-target metrics, integration failure handling, the 4 write workflows). Sources: the pilot pack (`delivery_pack.zip`: `README.md`, `client_brief.md`, `kickoff_transcript.md`, `ndr_events.jsonl`, `sample_conversations.jsonl`; the copies in `data/source/` are byte-identical to the ZIP). Every result below was produced by running the test or check named; nothing is estimated.

**Status.** PASS: verified by an executed test. PASS (mock): verified against a mock shaped like the provider's documented API, not against the real provider. BLOCKED: cannot run without credentials, approval or data that does not exist. MISSING: the product does not implement it. Case types: P positive, N negative, B boundary, I integration, S security, R regression, F failure recovery.

**Sources.** B = client brief, K = kick-off transcript, P = pack README / datasets.

## Requirements

| ID | Requirement | Src | Case types required | Tests and evidence | Status |
|---|---|---|---|---|---|
| R01 | Reach every NDR customer within 30 min of the failed attempt | B | P I B | `test_sync_reads_every_page_and_stores_every_event_once` (all 2,000 contacted in the sync that first sees them), `test_polling_interval_supports_contact_within_30_minutes` (poll every 10 min), 2,000 × `test_event_is_ingested_and_contacted_in_language`; measured per NDR by `test_contact_within_30_minutes_counts_each_ndr_against_its_failed_attempt` (attempt time → first message, 30 min exactly counts as within) | PASS (mechanism and measurement). The real-world figure is **NOT YET MEASURABLE**: production runs with `AUTO_CONTACT_NEW_NDRS=false` and has no live customers |
| R02 | On chat | B | P I | Web chat: all of the above; WhatsApp Cloud API: 30 tests in `test_channels.py`, plus `test_whatsapp_invalid_access_token_fails_at_once_without_retries`, `test_whatsapp_timeout_is_retried_then_delivered`, `test_whatsapp_settings_are_validated` | PASS (web); WhatsApp PASS (mock), live **BLOCKED** (no Meta app) |
| R03 | Reply in the customer's language: English, Hinglish (Roman), Hindi (Devanagari), Tamil | K | P N I | 300 gold (`reply_language` check), wording variations in `test_intent_variations.py`, `test_generalisation.py`, `test_language_ideas.py`, 2,000 openers (script per language), `test_hindi_reattempt_replies_in_devanagari`, `test_tamil_reattempt_replies_in_tamil`, `test_hinglish_reattempt`, `test_language_detection` | PASS |
| R04 | Follow a customer who switches language | K | P | `test_language_switches_to_the_customers_language` | PASS |
| R05 | Offer a new delivery slot and book it | B | P I R | 97 gold re-attempt conversations, offline and on the real sandbox | PASS |
| R06 | Re-attempt only today to +3 days, never Sunday, slots morning/afternoon/evening | B | P N B | `test_reattempt_window_today_to_plus_three_never_sunday` (7 weekdays × offsets −1…+5 = 49), `test_only_the_three_slots_are_bookable` (6), `test_today_is_bookable_and_written_once`, `test_saturday_customer_asking_for_tomorrow_is_not_booked_on_sunday`, `test_sunday_and_far_dates_are_refused`, `test_eval_on_a_friday_refuses_sunday_bookings`, `test_desk_reattempt_rejects_bad_dates_and_slots_without_writing` | PASS |
| R07 | Corrected address: house number, landmark, pincode | K | P N B | 55 gold address conversations (line1, landmark, pincode written exactly), `test_address_without_a_pincode_is_never_written`, `test_full_address_is_written_once_with_house_landmark_and_pincode`, `test_address_collected_over_several_turns` | PASS. The gold labels allow an empty landmark, so the agent does not insist on one |
| R08 | Check the pincode with the TMS before writing the address; unserved pincodes rejected | K | P N I | `test_unserviceable_pincode_checked_before_write`, `test_incorrect_pincode_is_rejected_then_corrected`, `test_address_with_unserviceable_pincode_is_checked_and_never_written`, `test_desk_address_update_checks_the_pincode_first` | PASS |
| R09 | COD not ready: switch to prepaid through the TMS payment link, no discount | K | P N I | 31 gold prepaid conversations, `test_prepaid_conversion`, `test_cash_not_ready_gets_an_offer_not_a_write` | PASS |
| R10 | Write the outcome into the TMS | B | P I | Gold writes checked exactly once against the double (300) and read back from the **real sandbox** (live run below); `test_timeline_records_customer_ai_api_and_status` | PASS |
| R11 | Desk sees every conversation | B | P S | `test_desk_sees_every_conversation_and_can_take_over_any`, `test_conversation_list_filters_and_paging_in_sql`, browser workflows | PASS |
| R12 | Desk can take over any conversation and hand back | B | P N S | `test_takeover_desk_reply_and_hand_back_is_recorded_and_reversible` (every table counted before and after), `test_takeover_twice_and_resume_twice_do_not_duplicate_records`, `test_opted_out_customer_cannot_be_handed_back_to_the_ai`, `test_human_takeover_silences_ai_until_resumed`, `test_takeover_over_http_blocks_ai_and_allows_operator`, `test_desk_sees_every_conversation_and_can_take_over_any`, browser workflow | PASS |
| R13 | No reply: one reminder, then the desk; no spam | K | P B R | 21 gold no-reply conversations, `test_no_reply_one_reminder_then_handoff`, `test_silent_customer_gets_one_reminder_then_a_handoff` (120 / 240 min timing), `test_follow_up_skips_replied_desk_owned_opted_out_and_eval_conversations` | PASS |
| R14 | STOP: call the opt-out endpoint, never message again | B K | P N B S | `test_a_stop_written_to_the_desk_is_final` (STOP while a person has the conversation), `test_stop_is_permanent_for_the_customer_not_just_the_shipment` (a later NDR on another shipment to the same phone gets nothing; another customer still does; fails if the opt-out is per shipment), `test_whatsapp_stop_in_every_language_opts_out_once_and_silences_the_channel` (signed Meta webhook, 4 languages, a redelivered STOP counted once), 15 gold, `test_stop_in_every_language_opts_out_once_and_silences_everything` (4 languages × at start / mid-confirmation), `test_stop_opt_out_and_never_message_again` (another NDR for the same phone is not contacted), `test_opt_out_variants_are_never_read_as_anything_else`, `test_stop_over_whatsapp_opts_out_and_silences_the_channel` | PASS |
| R15 | Abusive customers: end politely | K | P N | 20 gold close-politely conversations, `test_abusive_message_closed_politely_without_write` | PASS |
| R16 | "I never ordered this", insisted: mark RTO, don't argue | K | P N | 26 gold RTO conversations, `test_refusal_confirms_then_rto`, `test_refusal_then_change_of_mind_keeps_the_order` | PASS |
| R17 | Nobody promises refunds, discounts or free delivery (AI, desk, brand text) | B K | P N S R | 17 gold no-promise conversations; every agent message in 300 gold checked by the outgoing guard; `test_outgoing_guard_catches_promises`, `test_outgoing_guard_catches_refund_promises` (10, 4 languages), `test_outgoing_guard_allows_honest_refusals` (7), `test_operator_cannot_promise_discounts`, `test_desk_cannot_run_an_unsupported_action`, `test_brand_settings_validation` | PASS |
| R18 | Never tell the customer it worked unless the TMS confirmed | K (constraint) | N F | `test_tms_outage_is_honest_and_recovers_with_same_key`, `test_desk_action_during_a_tms_outage_reports_failure_not_success`, `test_graph_errors_retry_then_fail_honestly`, `test_twilio_bad_credentials_are_recorded_as_failed_never_as_placed`, `test_simulated_call_is_recorded_never_placed_and_capped_at_two` | PASS |
| R19 | Poll the NDR feed even though there is a webhook | K | P I R | `test_webhook_then_poll_then_webhook_replay_gives_one_conversation`, `test_webhook_rejects_records_that_are_not_ndrs`, `test_tms_webhook_needs_its_own_token_when_set_or_in_production` | PASS |
| R20 | Paginated feed, 50 per page: read every page | K | P B I | `test_ndr_retrieval_and_pagination_reads_every_page` (123 events), `test_sync_reads_every_page_and_stores_every_event_once` (2,000 events, ≥ 40 pages) | PASS |
| R21 | 30 requests/min per key | K | B F | `test_rate_limiter_keeps_under_30_per_minute`, `test_429_waits_for_retry_after`; live 300 run on the real sandbox completed under the limit | PASS |
| R22 | The TMS returns 500s: retry | K | F | `test_retry_after_http_500_then_success`, `test_retries_exhausted_raises_unavailable`, `test_failed_tms_write_is_recovered_by_the_background_job_exactly_once` | PASS |
| R23 | Send an Idempotency-Key on writes | K | P N | `test_writes_require_idempotency_key`, `test_idempotency_key_is_unique_at_the_database_level` | PASS |
| R24 | Never double-book a re-attempt | B K | N F I | `test_reattempt_applied_but_answer_lost_is_not_booked_twice` (the kick-off incident; fails against a TMS that ignores the key), `test_idempotent_replay_does_not_double_book`, `test_duplicate_confirmation_does_not_double_book`, `test_same_write_twice_is_suppressed_by_our_ledger`, `test_concurrent_writes_from_parallel_requests`; live run: no duplicate timeline events | PASS |
| R25 | Do not break the sandbox | B | F | Rate limiter, keyed writes, live 300 run with retries on 429/500 | PASS |
| R26 | No phone numbers or addresses in third-party AI prompts | B K | S | `test_llm_redaction_removes_every_address_segment_and_number`, `test_llm_fallback_receives_only_redacted_text`, `test_sdk_request_uses_structured_output_fallbacks_and_isolates_customer_text` | PASS (mock). A real Claude call is **BLOCKED** (no key); redaction happens before the request, so the mock sees exactly what Claude would. Failure handling: `test_rejected_key_or_unknown_model_stops_calling_and_is_reported` (401/403/404), `test_rules_carry_the_conversation_when_claude_rejects_the_key`, `test_bad_anthropic_keys_disable_the_llm_with_a_reason` |
| R27 | No phone numbers or addresses in logs | B K | S | `test_log_filter_masks_phone_email_and_pincode`, `test_json_logs_mask_pii_and_carry_the_request_id` | PASS |
| R28 | Console reads without the desk token are masked | — (from R26/R27) | S | 2,000 × `test_event_is_ingested_and_contacted_in_language` (anonymous shipment read has no phone or address line), `test_console_reads_are_pii_masked_unless_token`, `test_csv_reports_have_no_customer_identity` | PASS |
| R29 | Show how many were rescued | K | P | `test_csv_exports_neutralise_spreadsheet_formulas` (exports open safely in a spreadsheet), `test_dashboard_figures_match_an_independent_count` (27 gold conversations, 3 per outcome, figures recomputed from the database), `test_dashboard_metrics`, `test_metrics_filters_groups_funnel_and_resolution_time` | PASS |
| R30 | Cost per rescued shipment (finance threshold ₹10) | K | P | `ai_cost_inr_per_rescue` is 0 with rules only (`test_dashboard_figures_match_an_independent_count`); offline report: LLM cost $0.0 | PASS for the rules path. Cost with Claude **BLOCKED** (no key) |
| R31 | Success metric: RTO rate below 24 % (from 31 %) | B | P | `GET /api/metrics/business` → `rto_rate` over NDR shipments with a final status; `test_rto_rate_needs_final_statuses_and_then_counts_them`, shown in the console's Pilot targets card (`targets.test.tsx`) | PASS (the measurement). The figure is **NOT YET MEASURABLE**: the sandbox reports RTOs but never a delivery, so there is no denominator. The brief's 31 % baseline is over all COD shipments, which the TMS feed does not expose; the app measures NDR shipments and says so |
| R32 | Success metric: re-attempt success above 70 % | B | P | `reattempt_success_rate`: delivered ÷ (delivered + failed), failed = RTO or a new NDR for the same shipment after the booking; a read-only job re-reads booked shipments from the TMS. `test_reattempt_success_uses_the_tms_view_after_booking` (2/3 = 66.7 % NOT_MET, then 3/4 = 75 % MET), `test_refresh_job_never_rereads_finished_shipments_and_survives_an_outage` | PASS (the measurement). **NOT YET MEASURABLE** on the sandbox (no deliveries) |
| R33 | Success metric: median time to resolve under 2 h | B | P | `median_minutes_to_resolve` recomputed in `test_dashboard_figures_match_an_independent_count`; target status in `test_median_time_to_resolve_against_the_two_hour_target` | PASS (the metric). The real-world figure needs live traffic |
| R33a | Delivery/re-attempt conversion and customer response rate (reporting) | B | P | `reattempt_conversion`, `rescue_conversion`, `response_rate`: `test_response_rate_and_conversions_and_scope` (evaluator conversations excluded), `test_without_data_every_metric_is_not_yet_measurable`, `test_sandbox_figures_are_never_labelled_real_world` | PASS (the measurement). No real-world figures yet |
| R34 | Evaluation API: `POST /api/eval/conversations`, `.../messages`, silence as an empty list | P | P N I | 300 × `test_gold_conversation_over_http`, `test_eval_endpoints_contract_and_write_back`, `test_eval_errors`, `test_eval_empty_messages_means_silence`, `test_eval_start_is_idempotent_per_ndr` | PASS |
| R35 | The right opener for each of the 5 NDR reasons | P | P | 2,000 per-event openers (reason phrase checked, 0 ambiguity between reasons in all 4 languages) | PASS |
| R36 | Off-topic: steer back to the delivery | P (gold) | P | 18 gold redirect conversations, `test_off_topic_is_redirected` | PASS |
| R37 | Every gold outcome reachable: reattempt, address_update, prepaid, rto, no_reply, close_politely, redirect, no_promise, opt_out | P | P R | 300/300 offline over HTTP; live sandbox run (below) | PASS |
| R38 | Desk actions and writes need a staff account with the right role, or the shared desk token; lockout after wrong attempts | — (security) | S N | `test_anonymous_reads_over_budget_get_429_with_retry_after`, `test_each_client_has_its_own_budget_and_forged_forwarding_headers_do_not_help`, `test_health_probes_and_signed_webhooks_are_never_limited` `test_on_render_visitors_behind_the_same_proxies_do_not_share_a_budget`, `test_on_render_a_brute_force_attack_does_not_lock_out_the_desk` (per-client limits and client identity, `test_rate_limit.py`, 18 tests), `test_a_rejected_tms_key_leaves_no_tenant_behind`, `test_mutations_require_ops_token`, `test_wrong_ops_tokens_lock_the_client_out`, `test_lockout_is_per_client_behind_the_proxy`, `test_staff_access.py` (38 tests), production: 401 without a token ; `test_m5_m6.py` (owner of a conversation, audit log, system logs) | PASS |
| R39 | A slow, failing sandbox: timeouts and outages handled, writes recovered | B K | F | `test_tms_outage_is_honest_and_recovers_with_same_key`, `test_failed_tms_write_is_recovered_by_the_background_job_exactly_once`, `test_scheduler_runs_each_job_and_survives_a_failing_one`, `test_sandbox_tms_error_is_reported_as_502` | PASS |
| R40 | Prompt injection cannot trigger writes | — (security) | S | `test_injection_cannot_trigger_writes`, `test_injection_right_after_the_opener_writes_nothing`, `test_prompt_injection_is_just_text`, `test_llm_yes_cannot_confirm_a_write` | PASS |
| R41 | Voice call follow-up (bonus): consent, quiet hours 20:00–09:00 IST, 2 attempts | bonus | P N B C | `test_a_replayed_earlier_twilio_status_never_moves_a_live_call_backwards`, `test_a_replayed_keypress_is_recorded_once_and_does_not_reclaim_the_case` (signed callbacks replayed), `test_simultaneous_call_requests_never_exceed_the_two_call_limit` (4 simultaneous requests, each with its own database session: 2 calls; PostgreSQL and SQLite), `test_no_calls_between_20_00_and_09_00_ist` (7 boundaries), `test_quiet_hours_consent_and_attempt_limits`, 13 Twilio tests, `test_two_call_limit_holds_across_failures_and_successes`, `test_twilio_status_callbacks_are_idempotent_and_never_go_backwards`, `test_health_reports_voice_live_only_when_calls_can_really_be_placed`, browser workflow (third call refused) | PASS (mock / simulated). A real call is **BLOCKED** (no Twilio account) |
| R42 | Brand settings: tone, languages, allowed actions (good-to-have) | — | P N | `test_brand_settings_validation`, `test_brand_disallowed_action_is_never_executed`, `test_brand_update_changes_only_that_brand_and_can_be_reverted_exactly`, `test_invalid_brand_updates_change_nothing` (8 cases, incl. a NUL character that PostgreSQL would refuse), `test_brand_config.py` (94: two differently set brands side by side, tone, reply language, sign-off, defaults, broken values; every combination of allowed actions in four languages; the desk and the recovery job are bound too) | PASS (until 25 Dec 2026 tone, languages and sign-off were stored and shown but not used by the agent) |
| R43 | Pilot measurement: delivery success percentage (final brief) | B | P | `delivery_success_rate`: delivered ÷ shipments with a final status; NOT YET MEASURABLE until the TMS reports a delivery, even when RTOs exist (`test_rto_rate_needs_final_statuses_and_then_counts_them`, `test_without_data_every_metric_is_not_yet_measurable`) | PASS |
| R44 | The evaluation API cannot speak for a desk conversation (security, found in the final pass) | — (security) | S | `test_an_evaluator_conversation_cannot_be_driven_with_the_id_the_console_shows` (the listed bare id, a wrong or truncated secret: 404, no rows, no TMS write; fails if the secret check is removed), `test_the_secret_half_of_an_evaluation_id_never_reaches_the_logs`, `test_eval_api_cannot_speak_for_a_desk_conversation` (live, simulator, WhatsApp: 404 on messages, 409 on start, no rows and no TMS write) | PASS |
| R45 | No TMS write without an explicit yes to exactly the proposed action (safety) | — (from B: customer decides) | P N S | `test_hostile_consent.py` (950: 600 near-yes messages by separate authors, a third of them driven through the agent), `test_clauses.py` (83: over 2,000 yeses with an ending that takes them back), `test_consent.py` (249: 406 near-yes combinations, borderline messages against each kind of pending write), `test_yes_to_another_action_is_not_consent`, `test_not_consent_to_anything`, `test_confirming_with_another_action_writes_nothing` | PASS |

**Totals: 45 requirements** (R33a, the conversion and response-rate reporting from the completion brief, was added; R43 delivery success and R44 evaluation-API isolation in the final pass). PASS 45; MISSING 0; FAIL 0. Of these, 4 have a live part that is BLOCKED (R02 real WhatsApp, R26 and R30 real Claude, R41 real calls), and 6 requirements have business figures that are measured by tested code but are NOT YET MEASURABLE without live traffic (R01 contact within 30 min, R31 RTO rate, R32 re-attempt success, R33 median time to resolve, R33a conversion and response rates, R43 delivery success).

Case types: 91 are required across the 45 requirements (C = concurrency) (the letters in the table); each has at least one executed test, apart from the live parts listed as BLOCKED.

## Strict acceptance status (23 Dec 2026)

The PASS column above means the behaviour is verified by executed tests against the TMS sandbox, the Meta and Twilio test doubles, or the mocked Claude API. Under stricter labels, a requirement is COMPLETE only when it works with real providers and its evidence covers the whole requirement:

| Status | Count | Requirements |
|---|---|---|
| COMPLETE: implemented and verified, no external part missing | 34 | R03–R29 (27 requirements); R34–R37, R39 and R40; R42 |
| PARTIALLY COMPLETE: implementation verified, a live or data part missing | 4 | R30 (cost per rescue: ₹0 on the rules path is measured, cost with Claude is not); R33a and R43 (reporting implemented and tested; no real-world figure yet); R41 (voice: verified with simulated calls and a Twilio test double, never a real call) |
| BLOCKED: needs an account, spending, approval or real pilot data | 5 | R01 (contact within 30 min of real customers: needs WhatsApp live and `AUTO_CONTACT_NEW_NDRS=true`); R02 (WhatsApp live: Meta app); R31, R32 and R33 (the 4-week targets: need live traffic and TMS delivery reports) |
| Failed at commit 654fcab, fixed and tested since | 2 | R38 and R44: up to that commit the evaluation API could act on desk conversations without the desk token. COMPLETE in production once `/api/health` reports a later commit |
| NOT APPLICABLE | 0 | |

R26 (no phone numbers or addresses sent to Claude) counts as COMPLETE: the redaction runs before the request is built, and the tests inspect the request the SDK would send. A real Claude call would exercise the same code, and it is still untested.

Where they come from: 33 of the 45 are in the original sources. 29 are from the client brief and the kick-off call (R01–R03, R05–R17, R19–R26, R29–R33) and 4 from the pilot pack and evaluation (R34–R37). Of these 33, **27 are COMPLETE**, R30 is PARTIALLY COMPLETE, and R01, R02, R31, R32 and R33 are BLOCKED. The other 12 are safety derivations (R04, R18, R27, R28, R38, R39, R40), bonus or good-to-have (R41, R42), later briefs (R33a, R43) and a security fix (R44).

## Datasets

| Dataset | Covered | How |
|---|---|---|
| 300 gold conversations | **300/300 individually** | `test_gold_scenarios.py`: one test per conversation id through the HTTP evaluation API, graded on outcome, the exact TMS write once and nothing else, date/slot, address, payment, RTO, opt-out, silence after STOP, promise guard, no phone echoed, reply language. Negative control: the same test with a wrong gold label fails for each of the 9 outcomes. Also on the real sandbox: see below |
| 2,000 NDR events | **2,000/2,000 individually** | `test_ndr_dataset.py`: the real sync job reads every page of a TMS double holding all 2,000; each event is stored exactly once (shipment, NDR event, one conversation), opened in the customer's language with the opener for its reason, brand, item and STOP hint, COD amount when cash was not ready; the opener never contains the phone, address line or pincode; anonymous console reads are masked. A second sync creates nothing and sends nothing; polling never writes to the TMS |

On a fresh public clone these tests run on `data/sample/` (the 300 conversations byte-identical, 2,000 synthetic events with the same schema and mix), so nothing private is needed.

## Real TMS sandbox: all 300 scenarios

Run on 23 Dec 2026 (IST) against `https://d2fx6o52qv8n2b.cloudfront.net` on a separate sandbox tenant, never production: for each gold conversation a fresh sandbox NDR (`POST /v1/sandbox/ndr`, reason and language from the sample), the conversation driven through this app's evaluation API (local, throwaway database), then the shipment read back from the sandbox and graded. Grading as `scripts/live_smoke.py`: the outcome; the exact write in the TMS (date and slot for today + the gold offset, line1 + landmark + pincode, `PREPAID_*`, `RTO_CONFIRMED`, `opted_out`); for the 4 no-write outcomes the shipment untouched; after STOP a further message gets no reply; no duplicate timeline event.

**Result: 300/300 passed.** By outcome: reattempt 97/97, address_update 55/55, prepaid 31/31, rto 26/26, no_reply 21/21, close_politely 20/20, redirect 18/18, no_promise 17/17, opt_out 15/15. By language: en 94/94, hinglish 88/88, hi 69/69, ta 49/49. Duplicate writes: none.

The sandbox misbehaved as the kick-off warned and the app recovered every time: 48 HTTP 500s and 26 HTTP 429s, each followed by a successful retry. Writes: 98 re-attempts, 56 addresses, 31 payment-mode changes, 27 RTOs and 15 opt-outs, which is exactly one per scenario (plus one each from a 4-scenario trial run beforehand). Pincodes appeared as `[PINCODE]` in the logs.

Per-scenario results (both the offline HTTP run and the live run, with state, outcome, TMS status, date/slot, payment mode, opt-out flag and TMS events) are kept in a private file and can be reproduced with the commands above.

**Rerun in the final pass (23 Dec 2026, on the final code), on a new sandbox tenant and a throwaway local database: 300/300 passed again.** By outcome: reattempt 97/97, address_update 55/55, prepaid 31/31 (the sandbox shows `PREPAID_PENDING`: payment link sent), rto 26/26, no_reply 21/21, close_politely 20/20, redirect 18/18, no_promise 17/17, opt_out 15/15. By language: en 94/94, hinglish 88/88, hi 69/69, ta 49/49. Writes: 97 re-attempts, 55 addresses, 31 payment-mode changes, 26 RTOs, 15 opt-outs, one per scenario, and none in the 76 scenarios whose outcome must not write. The sandbox answered 52 times with HTTP 500 and 31 times with 429 out of 916 calls, and every one was retried successfully. The CSV above holds this run.

## Not verified (and why)

| Item | Status | Needs |
|---|---|---|
| Real Claude classification and its cost per rescue | BLOCKED | `ANTHROPIC_API_KEY` with credits (purchase needs approval) |
| Real WhatsApp message | BLOCKED | Meta developer app with the free test number |
| Real phone call | BLOCKED | Twilio account; Indian mobiles may need a paid upgrade |
| The 4 write workflows on production | BLOCKED | Owner approval (they change production records); verified over HTTP on an isolated database (`test_write_workflows.py`, 26 tests, including the production plan step by step); plan with exact row changes in [PRODUCTION_PLAN.md](PRODUCTION_PLAN.md) and in the browser on an isolated stack |
| Real-world pilot targets (contact within 30 min, re-attempt success > 70 %, RTO < 24 %, median < 2 h, conversion, response rate) | NOT YET MEASURABLE | Live traffic: `AUTO_CONTACT_NEW_NDRS=true` with real customers, and a TMS that reports deliveries. The measurement is implemented and tested (`test_business_metrics.py`) |

## Dataset and dashboard check (24 Dec 2026)

Each row names the tests that prove it, with their results in the final run (read from the result files, not from the source). "SQLite / PostgreSQL" counts passed / failed / skipped.

| Points | Requirement | Backend tests | SQLite / PostgreSQL | Console tests (Vitest) | Browser steps |
|---|---|---|---|---|---|
| 1, 2, 16 | Original file found; rows, columns, unique ids, duplicates, empty values | `test_the_original_dataset_is_whole`, `test_dataset_shape` | 3/0/0 · 3/0/0 | – | – |
| 3, 19 | All 2,000 events reach the database, once each, field by field | `test_sync_reads_every_page_and_stores_every_event_once`, `test_event_is_ingested_and_contacted_in_language`, `test_ndrs_closed_before_the_first_sync_are_imported_with_their_status`, `test_many_closed_ndrs_arrive_over_several_syncs` | 2,003/0/0 · 2,003/0/0 | – | – |
| 4, 10 | No wrong limit: pages, search, filters and totals | `test_pages_cover_every_record_exactly_once`, `test_every_ndr_figure_follows_the_filters`, `test_the_date_range_applies_to_ndrs_and_to_the_conversation_list` | 3/0/0 · 3/0/0 | a filter goes to the URL and the request, and resets the page; pages through more conversations than fit, and a new filter starts at page 1 (all passed) | shipments: next page; shipments: filter by reason + search (all OK) |
| 5, 6, 8, 17 | Evaluation kept apart from customers | `test_evaluation_conversations_never_count_as_customers`, `test_the_scenario_list_is_the_gold_file` | 2/0/0 · 2/0/0 | starts with the customers; tests are one click away and never mixed in; lists the gold cases apart from conversations, with search, filters and pages (all passed) | conversations: tests are kept apart from customers (all OK) |
| 7, 12 | Shipments, NDR events, conversations and scenarios counted separately | `test_the_summary_counts_the_database_and_keeps_the_scenarios_out_of_it` | 1/0/0 · 1/0/0 | tells NDR events, shipments, conversations and scenarios apart (all passed) | counts on the page equal the API: events, shipments, conversations, scenarios (all OK) |
| 9 | KPIs come from the database | `test_dashboard_figures_match_an_independent_count`, `test_dashboard_metrics` | 2/0/0 · 2/0/0 | KPIs come straight from the metrics, with rates explained (all passed) | – |
| 11 | Source of each record shown | `test_each_record_has_the_right_source`, `test_a_real_tms_gives_live_records`, `test_a_dataset_record_stays_one_after_an_evaluation` | 3/0/0 · 3/0/0 | shows and filters the record source, and exports the same view (all passed) | shipments: record source column and filter (all OK) |
| 13 | No duplicates | `test_second_sync_creates_nothing_and_sends_nothing`, `test_the_same_job_twice_adds_nothing` | 2/0/0 · 2/0/0 | – | – |
| 14 | Nothing invented; demo records apart | `test_the_whole_demo_set_plays_as_labelled_and_only_once`, `test_no_job_and_no_button_touches_a_demo_record`, `test_uncontacted_ndrs_are_live_but_belong_to_no_channel` | 3/0/0 · 3/0/0 | test figures are marked as such and show no customer times or savings (all passed) | – |
| 15 | No personal data leaves the console | `test_the_shipment_export_follows_the_filters_and_holds_no_personal_data` | 1/0/0 · 1/0/0 | – | – |

Points 18 to 20: the original file is complete, so nothing was generated or replaced; `scripts/check_dataset.py` compared an isolated console with the file (2,000 of 2,000 events, same content) and the live console (1,998 of 2,000), with GET requests only.

## Shipments and the workflow (24 Dec 2026)

Tests are in `test_shipment_workflow.py` unless named otherwise. All passed on SQLite and on PostgreSQL.

| Requirement | Backend tests | Console tests and browser steps |
|---|---|---|
| Shipment, NDR and conversation linked by AWB, once each | `test_every_shipment_is_linked_to_its_own_ndr`, `test_a_broken_link_would_be_reported` | a wrong link between records is shown, not hidden |
| Workflow status and counts | `test_the_status_follows_the_conversation` | counts every workflow status over all records, each count a link to its records |
| No conversation is invented | `test_a_shipment_without_a_conversation_says_so` | shipment without a conversation: next step prepared, nothing sent |
| Eligible NDRs and the next action | `test_the_agent_prepares_the_next_step_and_sends_nothing`, `test_the_queue_puts_the_last_chances_first` | lists the eligible NDRs in order of urgency, with pages and what is not allowed |
| STOP | `test_stop_blocks_every_shipment_of_that_customer`, `test_the_opt_out_shown_is_the_opt_out_enforced` | an opted-out customer cannot be contacted, even with the token |
| Closed and replaced NDRs | `test_a_closed_ndr_is_never_contacted`, `test_an_older_ndr_of_the_same_shipment_is_not_contacted` | a blocked NDR cannot be contacted, and says why |
| One conversation per NDR | `test_ten_starts_at_once_make_one_conversation` | – |
| Filters and pages cover all records | `test_the_status_follows_the_conversation` (every filter, all pages) | shipments: every workflow count equals the records behind it, on all pages |
| WhatsApp and voice off | `test_whatsapp_and_voice_are_off_without_credentials_and_permission` | shows the prepared next step, and that nothing was sent |
| Tests and demo records apart | `test_evaluation_and_demo_records_stay_apart`, `test_an_evaluators_own_account_is_not_the_desks_work` | conversations: tests are kept apart from customers |

## NDR event to TMS write-back (24 Dec 2026)

Backend tests are in `test_customer_chat.py`, console tests in `chat.test.tsx`. All passed on SQLite and on PostgreSQL. "Sandbox" means the same case was also run against the real TMS sandbox on an isolated database.

| Requirement | Backend tests | Console tests, browser steps, sandbox |
|---|---|---|
| Customer chat on a selected AWB, labelled as a simulation | `test_the_chat_is_one_simulation_per_ndr_and_nothing_operational`, `test_who_and_what_cannot_be_simulated` | says that it is a simulation and offers every eligible NDR; opens the simulation, never the real conversation |
| Slot, address, online payment, not ordered and return, in English, Hinglish, Hindi and Tamil | `test_from_the_ndr_to_the_confirmed_write_in_every_language` (20 cases) | one complete workflow per language in the browser, against the sandbox (not all 20 cases) |
| STOP | `test_stop_ends_it_in_every_language` | after STOP there is nothing left to send; browser; sandbox |
| Unclear answers, escalation | `test_an_unclear_answer_is_asked_again_and_then_goes_to_the_desk` | browser; sandbox |
| Nothing is written without a yes | `test_a_refused_proposal_is_not_written`, `test_away_on_the_proposed_day_is_no_yes` | shows a proposal as a proposal: nothing is written yet |
| The TMS answer is verified | `test_a_200_that_does_not_show_the_change_is_not_a_success`, `test_confirmation_needs_the_very_change_that_was_asked_for` | shows the real result of a write |
| Failure, retry, no double booking | `test_an_outage_is_admitted_and_the_same_write_goes_through_later`, `test_one_server_error_is_retried_without_a_second_booking`, `test_recovery_leaves_a_write_alone_that_is_still_on_its_way` | sandbox, behind a local relay that was switched off for the outage |
| Desk takeover | `test_the_desk_can_take_a_simulated_chat_over` | – |
| Dashboard figures | `test_the_chat_is_one_simulation_per_ndr_and_nothing_operational` | overview: workflow figures equal the API, one column per kind of conversation |
| Privacy | `test_public_lists_mask_what_the_customer_wrote` | – |

## Demo coverage of the NDR shipments (24 Dec 2026)

Backend tests are in `test_demo_coverage.py`, console tests under "Demo coverage" in `shipments.test.tsx`.

| Requirement | Backend tests | Console tests, browser steps |
|---|---|---|
| One conversation per eligible NDR, on its own AWB and NDR event, through the real agent | `test_every_eligible_ndr_gets_one_linked_conversation` | overview: demo coverage equals the API |
| No duplicate conversation or write, resume after a stop | `test_a_second_run_adds_nothing`, `test_a_run_that_was_stopped_goes_on_where_it_stopped` | – |
| Closed, opted-out and operational NDRs are left alone and stay visible | `test_who_may_not_be_contacted_gets_no_conversation` | names the reasons on the card |
| Only confirmed writes count | `test_an_outage_is_not_a_success_and_is_made_good_later` | – |
| Sandbox only, WhatsApp and voice off | `test_it_refuses_an_environment_that_could_reach_somebody` | says that nobody was messaged |
| Date filter, pages, CSV | `test_the_date_filter_counts_days_in_india`, `test_the_export_and_the_pages_hold_every_record_once` | sends the date range to the list and the export; browser: list, last page and CSV alike |
