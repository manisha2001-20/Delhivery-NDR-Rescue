# Live integrations: account setup and verification

The code for all three integrations is complete and tested against mocked provider APIs (see [TESTING.md](TESTING.md)). This guide connects real accounts. Each step says whether it costs money. **Nothing here should be paid for without the project owner's approval.**

Put every secret in the server's environment (Render → `ndr-rescue-api` → Environment, or the local `.env`). Never in code, chat or commits. The live WhatsApp and Twilio steps need the API deployed at a public HTTPS URL (see [DEPLOYMENT.md](DEPLOYMENT.md)), because the providers call our webhooks.

Pricing below is from third-party summaries in December 2026; confirm on the providers' own pages.

## Status on 23 Dec 2026: none of the three is live
No credentials are configured locally or on Render, and no real Claude, WhatsApp or Twilio request has been made. `python scripts/integration_check.py claude|whatsapp|twilio` reports each one as not configured. The automated tests below are **mocked**: they prove our handling of each API's documented responses, not that a real account works. An integration counts as live only after the "Done when" check at the end of this guide has passed against the real provider.

| Integration | Mocked tests (offline, every run) | Live check (needs credentials; you run it) |
|---|---|---|
| Claude | `test_llm_fallback.py`, `test_integration_hardening.py` (Claude part) | `scripts/integration_check.py claude` (free), `scripts/llm_live_check.py` (~$0.09) |
| WhatsApp | `test_channels.py`, `test_integration_hardening.py` (WhatsApp part) | `scripts/integration_check.py whatsapp [--send-test]` |
| Twilio | `test_channels.py` (voice part), `test_integration_hardening.py` (Twilio part) | `scripts/integration_check.py twilio [--call-test]` |

## Storing the keys safely
- **Render:** `ndr-rescue-api` → Environment → Add environment variable. In `render.yaml` every secret is `sync: false`, so a blueprint sync never overwrites or exposes it. Saving triggers a redeploy.
- **Local:** the repository's `.env` (gitignored). Never `.env.example`, which is committed.
- Paste the value only. Surrounding spaces, newlines and quotes are removed at start-up, so a value copied with them still works.
- After saving, open `GET /api/health`. `checks.llm`, `checks.whatsapp` and `checks.voice` each list `config_problems`: a placeholder, a wrong format or a missing companion setting, named without echoing the secret. An integration with problems stays off instead of failing on every message.
- To rotate a key: create the new one, replace the value on Render, wait for the redeploy, check `/api/health`, then revoke the old one at the provider.

## What happens when a provider fails
| Failure | Claude | WhatsApp | Twilio |
|---|---|---|---|
| Wrong or revoked credential (401/403) | Not retried. Claude is switched off until restart, `/api/health` shows `disabled_reason: api_key_rejected`, and the rules answer every message. | Not retried. The message is marked `failed` with the provider's error, and the console shows "not sent". | The call is recorded as `failed` with the error. It is never shown as placed. |
| Unknown model (404) | Same as above, `model_not_found` | n/a | n/a |
| No credits ("credit balance is too low", or 402) | Not retried, Claude off, `disabled_reason: insufficient_credits`; tried again once an hour, so topping up needs no restart | n/a | n/a |
| Rate limit (429) or server error (5xx) | One SDK retry, then the rules answer. After 3 failures the circuit breaker skips Claude for 2 minutes. | Retried with the outbox, up to `WHATSAPP_MAX_SEND_ATTEMPTS` (3), then `failed`. | Recorded as `failed`; the conversation continues on chat. |
| Timeout or no connection | Same as 5xx (timeout `LLM_TIMEOUT_SECONDS`, 10 s) | Retried like a 5xx | Recorded as `failed` (10 s timeout) |
| Duplicate webhook | n/a | Deduplicated by message id: answered once | Status callbacks are idempotent |
| Forged webhook | n/a | Refused: `X-Hub-Signature-256` must match `WHATSAPP_APP_SECRET` | Refused: `X-Twilio-Signature` must match `TWILIO_AUTH_TOKEN` |

Claude is only a fallback for unclear messages. It cannot confirm a write or supply an address, so its outage never blocks a booking.

## Safety rules that apply to every live test
- **Pilot phone only.** Set `PILOT_TEST_PHONE` to your own mobile number. Live tests go only there: every sandbox NDR shares one placeholder customer phone that may belong to a stranger.
- Real WhatsApp messages go only to numbers in `WHATSAPP_RECIPIENT_ALLOWLIST`; real calls only to that list or `PILOT_TEST_PHONE`. Anything else is recorded as "not sent" / "blocked" with the reason.
- STOP, "don't call me" (on its own it counts as STOP; with "just message me" it ends only the calls), quiet hours (20:00–09:00 IST) and the 2-call limit apply in tests too.

## 1. Claude (Anthropic API)

### Exact Render steps
1. Render dashboard → **ndr-rescue-api** → **Environment** → **Add Environment Variable**.
2. Key `ANTHROPIC_API_KEY`, value: the key from the Claude Console (starts with `sk-ant-`). Paste only the key.
3. Optional: `LLM_MODEL` (default `claude-opus-5-6`), `LLM_EFFORT` (default `low`).
4. **Save Changes**. Render redeploys (about 3 minutes).
5. Verify (free, no model call): `curl https://ndr-rescue-api.onrender.com/api/health`. `checks.llm.enabled` is `true` and `config_problems` is `[]`. Then locally, with the key in `.env`: `python scripts/integration_check.py claude` lists the models the key can use.
6. Verify a real call (about $0.09, needs credits): `python scripts/llm_live_check.py --out eval_reports/llm_live.json`.
7. If `/api/health` shows `disabled_reason`, it names the cause (`api_key_rejected`, `insufficient_credits`, `model_not_found`, `permission_denied`). The console's Settings → System health shows the same.

| Step | Cost |
|---|---|
| Create a Claude Console account (separate from claude.ai) at platform.claude.com | Free |
| Billing → buy credits. New accounts no longer get free test credits; minimum purchase reported as $5, non-refundable, valid 1 year | **Paid: needs approval** |
| Settings → API keys → Create key | Free |

Then:
1. Add `ANTHROPIC_API_KEY=sk-ant-...` to `.env` (local) and to Render's Environment. A value that is not an Anthropic key (`sk-ant-` prefix) or looks like a placeholder is refused at start-up and listed in `/api/health` → `checks.llm.config_problems`. Optional: `LLM_MODEL` (default `claude-opus-5-6`), `LLM_EFFORT` (`low`), `LLM_TIMEOUT_SECONDS` (10), `LLM_MIN_CONFIDENCE` (0.6); out-of-range values are refused the same way.
2. `cd backend && python ../scripts/integration_check.py claude` (free: lists the models your key can use).
3. `python ../scripts/llm_live_check.py --out ../eval_reports/llm_live.json`: 24 hard messages in 4 languages. About 24 × ~600 input + ~60 output tokens at Opus 5.6 prices ($4 / $20 per million) ≈ **$0.09**.
4. Optional: `python ../scripts/run_eval.py --llm`: the 300 gold conversations with the fallback on (only unclear messages reach Claude).

`claude-opus-5-6` needs the Console organisation on 30-day data retention (the default). Customer text is redacted before it is sent.

## 2. WhatsApp Business Cloud API

### 2a. Free live test with Meta's test number
| Step | Cost |
|---|---|
| Meta developer account at developers.facebook.com, create an app of type **Business**, add the **WhatsApp** product | Free |
| WhatsApp → API Setup: Meta gives a **test sending number** and a temporary access token (24 h) | Free |
| "To" field → add your own mobile as a recipient and confirm the code sent to it (up to 5 recipients) | Free |
| Messages from the test number | Free (not billed by Meta) |

Credentials you need from Meta, and where each one is:
- **Access token**: WhatsApp → API Setup → "Temporary access token" (24 h). For longer: Business Settings → System users → generate a token with `whatsapp_business_messaging` and `whatsapp_business_management`.
- **Phone number ID**: WhatsApp → API Setup, under the test number. It is the numeric ID, not the phone number.
- **App secret**: App settings → Basic → App secret → Show. It verifies `X-Hub-Signature-256` on every webhook.
- **Verify token**: a random string you make up, e.g. `python -c "import secrets; print(secrets.token_urlsafe(24))"`.

Configuration (Render Environment):
```
WHATSAPP_ACCESS_TOKEN=<temporary token from API Setup>
WHATSAPP_PHONE_NUMBER_ID=<"Phone number ID" from API Setup: digits only, not the phone number>
WHATSAPP_APP_SECRET=<App settings → Basic → App secret>
WHATSAPP_VERIFY_TOKEN=<a random string of 16+ characters you choose>
WHATSAPP_OPENER_TEMPLATE=hello_world
WHATSAPP_TEMPLATE_LANGUAGE=en_US
PILOT_TEST_PHONE=<your 10-digit mobile>
WHATSAPP_RECIPIENT_ALLOWLIST=<your 10-digit mobile>
PUBLIC_BASE_URL=https://<render-url>
```
Webhook: WhatsApp → Configuration → Callback URL `https://<render-url>/api/whatsapp/webhook`, Verify token = `WHATSAPP_VERIFY_TOKEN` → Verify and save → subscribe to the **messages** field.

Verify:
1. `python ../scripts/integration_check.py whatsapp` (free, read-only).
2. `python ../scripts/integration_check.py whatsapp --send-test` sends one `hello_world` to your phone.
3. Console → Settings → Sandbox simulator → channel **WhatsApp to my pilot phone** → Create NDR. You receive `hello_world` (Meta's test template; a real deployment uses an approved NDR template). Reply e.g. `kal shaam ko bhej do`: the agent answers on WhatsApp in your language; reply `haan`: the re-attempt is written to the TMS. Watch the ticks (sent → delivered → read) in the console inbox.
4. Send `STOP`: one confirmation, then silence.

Limits of the test setup: the temporary token expires after 24 h (create a System User token for longer); the first message is Meta's generic `hello_world`, so the NDR details arrive after you reply.

### 2b. Production (for a real pilot)
| Step | Cost |
|---|---|
| Business verification in Meta Business Manager, a real business phone number, display name approval | Free, takes days |
| An NDR **utility** template, e.g. "Hi, your {{1}} order ({{2}}) could not be delivered. Reply here to choose a new time." with `WHATSAPP_TEMPLATE_PARAMS=brand,item` | Free to submit |
| Template messages to Indian numbers: utility ≈ ₹0.115 each; replies inside the 24 h window: first 1,000 service messages per month free | **Paid: needs approval** |
| A payment method on the WhatsApp Business account | **Needs approval** |

## 3. Twilio voice

| Step | Cost |
|---|---|
| Sign up at twilio.com; the trial includes a small credit | Free trial |
| Get a Twilio phone number (Console → Phone Numbers) | Uses trial credit |
| Verify your own mobile as a caller ID (Console → Verified Caller IDs) | Free |
| Calls on a trial: only to verified numbers, only within the sign-up country, with a trial notice before the message | Uses trial credit |
| Calls to Indian mobiles usually need Geo permissions for India enabled and may need an upgraded account and an international caller ID | **Upgrade is paid: needs approval** |

Configuration (Render Environment):
```
VOICE_PROVIDER=twilio
TWILIO_ACCOUNT_SID=AC...        # AC + 32 hex characters (Console → Account info)
TWILIO_AUTH_TOKEN=<from the Twilio Console>
TWILIO_FROM_NUMBER=+1...        # your Twilio number, E.164 with the +
PUBLIC_BASE_URL=https://<render-url>   # must be https: Twilio signs its callbacks to this URL
PILOT_TEST_PHONE=<your 10-digit mobile>
```
Verify:
1. `python ../scripts/integration_check.py twilio` (free: account type and status, number ownership, callback URL).
2. `python ../scripts/integration_check.py twilio --call-test`: one short test call to your phone (trial credit).
3. Console → a conversation → Details → **Call now**: the agent's script in the conversation's language (Hindi, English or Tamil); press 1 to hand the case to the desk. Status changes (ringing, completed, no-answer) appear in the voice-call card and the timeline.

`/api/health` → `checks.voice.live` is true only when all four values are valid. Simultaneous requests for a call (two desk clicks, or the job and a click) cannot exceed 2 calls per NDR: the attempt is reserved under a lock before Twilio is asked (`test_simultaneous_call_requests_never_exceed_the_two_call_limit`). Twilio's signature has no timestamp, so a captured callback could be replayed. A replayed earlier status never moves a call backwards, and a keypress counts once per call (`test_a_replayed_earlier_twilio_status_never_moves_a_live_call_backwards`, `test_a_replayed_keypress_is_recorded_once_and_does_not_reclaim_the_case`). WhatsApp messages are deduplicated by their message id, and delivery receipts only move forward. `VOICE_PROVIDER=simulated` is never live: its calls are recorded as "Simulated: nothing was dialled", and the 2-call limit per NDR applies to them too.

If a step fails, the integration check prints the provider's own error. Paste it (without secrets) to get help.

## What "done" looks like for each
| Integration | Done when |
|---|---|
| Claude | `llm_live_check.py` results saved in `eval_reports/llm_live.json` and summarised in TESTING.md |
| WhatsApp | A pilot conversation completed over real WhatsApp: template received, reply understood, TMS write confirmed, delivery ticks shown, STOP honoured |
| Twilio | A real call received on the pilot phone in each language you test, status callbacks recorded, keypress handed to the desk |
