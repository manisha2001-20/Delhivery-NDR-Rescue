# Live integrations: account setup and verification

The code for all three integrations is complete and tested against mocked provider APIs (see [TESTING.md](TESTING.md)). This guide connects real accounts. Each step says whether it costs money. **Nothing here should be paid for without the project owner's approval.**

Put every secret in the server's environment (Render → `ndr-rescue-api` → Environment, or the local `.env`). Never in code, chat or commits. The live WhatsApp and Twilio steps need the API deployed at a public HTTPS URL (see [DEPLOYMENT.md](DEPLOYMENT.md)), because the providers call our webhooks.

Pricing below is from third-party summaries in December 2026; confirm on the providers' own pages.

## Safety rules that apply to every live test
- **Pilot phone only.** Set `PILOT_TEST_PHONE` to your own mobile number. Live tests go only there: every sandbox NDR shares one placeholder customer phone that may belong to a stranger.
- Real WhatsApp messages go only to numbers in `WHATSAPP_RECIPIENT_ALLOWLIST`; real calls only to that list or `PILOT_TEST_PHONE`. Anything else is recorded as "not sent" / "blocked" with the reason.
- STOP, "don't call me", quiet hours (20:00–09:00 IST) and the 2-call limit apply in tests too.

## 1. Claude (Anthropic API)

| Step | Cost |
|---|---|
| Create a Claude Console account (separate from claude.ai) at platform.claude.com | Free |
| Billing → buy credits. New accounts no longer get free test credits; minimum purchase reported as $5, non-refundable, valid 1 year | **Paid: needs approval** |
| Settings → API keys → Create key | Free |

Then:
1. Add `ANTHROPIC_API_KEY=...` to `.env` (local) and to Render's Environment.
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

Configuration (Render Environment):
```
WHATSAPP_ACCESS_TOKEN=<temporary token from API Setup>
WHATSAPP_PHONE_NUMBER_ID=<"Phone number ID" from API Setup>
WHATSAPP_APP_SECRET=<App settings → Basic → App secret>
WHATSAPP_VERIFY_TOKEN=<any long random string you choose>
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
TWILIO_ACCOUNT_SID=AC...
TWILIO_AUTH_TOKEN=<from the Twilio Console>
TWILIO_FROM_NUMBER=+1...        # your Twilio number
PUBLIC_BASE_URL=https://<render-url>
PILOT_TEST_PHONE=<your 10-digit mobile>
```
Verify:
1. `python ../scripts/integration_check.py twilio` (free: account type and status, number ownership, callback URL).
2. `python ../scripts/integration_check.py twilio --call-test`: one short test call to your phone (trial credit).
3. Console → a conversation → Details → **Call now**: the agent's script in the conversation's language (Hindi, English or Tamil); press 1 to hand the case to the desk. Status changes (ringing, completed, no-answer) appear in the voice-call card and the timeline.

If a step fails, the integration check prints the provider's own error. Paste it (without secrets) to get help.

## What "done" looks like for each
| Integration | Done when |
|---|---|
| Claude | `llm_live_check.py` results saved in `eval_reports/llm_live.json` and summarised in TESTING.md |
| WhatsApp | A pilot conversation completed over real WhatsApp: template received, reply understood, TMS write confirmed, delivery ticks shown, STOP honoured |
| Twilio | A real call received on the pilot phone in each language you test, status callbacks recorded, keypress handed to the desk |
