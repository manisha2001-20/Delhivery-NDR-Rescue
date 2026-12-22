"""Check the live integrations' credentials, from the settings in the project's .env.

    cd backend
    python ../scripts/integration_check.py claude                    # free: lists models with your key
    python ../scripts/integration_check.py whatsapp                  # free: reads your WhatsApp number's profile
    python ../scripts/integration_check.py whatsapp --send-test      # sends ONE template message to PILOT_TEST_PHONE
    python ../scripts/integration_check.py twilio                    # free: reads the account and the From number
    python ../scripts/integration_check.py twilio --call-test        # places ONE call to PILOT_TEST_PHONE (uses credit)

Default checks are read-only and cost nothing. --send-test and --call-test can cost money (trial
credit or per-message pricing) and only ever go to PILOT_TEST_PHONE, which must be your own number.
Secrets are never printed.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import get_settings  # noqa: E402
from app.core.phones import to_e164_india  # noqa: E402

OK, FAIL = "OK  ", "FAIL"


def need(names: dict[str, str]) -> bool:
    missing = [k for k, v in names.items() if not v]
    for k in missing:
        print(f"{FAIL} {k} is not set in .env")
    return not missing


def claude() -> int:
    s = get_settings()
    if not need({"ANTHROPIC_API_KEY": s.anthropic_api_key}):
        return 1
    import anthropic
    try:
        models = [m.id for m in anthropic.Anthropic(api_key=s.anthropic_api_key, timeout=15).models.list(limit=50)]
    except anthropic.APIError as exc:
        print(f"{FAIL} Anthropic rejected the request: {type(exc).__name__}")
        return 1
    print(f"{OK} key accepted; {len(models)} models visible")
    print(f"{OK if s.llm_model in models else FAIL} configured model {s.llm_model} "
          f"{'is available' if s.llm_model in models else 'is NOT available to this key'}")
    print("Next: python ../scripts/llm_live_check.py --out ../eval_reports/llm_live.json   (a few cents)")
    return 0 if s.llm_model in models else 1


def whatsapp(send: bool, lang: str) -> int:
    s = get_settings()
    if not need({"WHATSAPP_ACCESS_TOKEN": s.whatsapp_access_token, "WHATSAPP_PHONE_NUMBER_ID": s.whatsapp_phone_number_id,
                 "WHATSAPP_APP_SECRET": s.whatsapp_app_secret, "WHATSAPP_VERIFY_TOKEN": s.whatsapp_verify_token}):
        return 1
    base = f"https://graph.facebook.com/{s.whatsapp_api_version}"
    h = {"Authorization": f"Bearer {s.whatsapp_access_token}"}
    r = httpx.get(f"{base}/{s.whatsapp_phone_number_id}", headers=h, timeout=15,
                  params={"fields": "display_phone_number,verified_name,quality_rating,code_verification_status"})
    if r.status_code != 200:
        print(f"{FAIL} Graph API {r.status_code}: {r.json().get('error', {}).get('message', '')[:160]}")
        return 1
    d = r.json()
    print(f"{OK} token accepted; sending number {d.get('display_phone_number')} ({d.get('verified_name')}), "
          f"quality {d.get('quality_rating', 'n/a')}, verification {d.get('code_verification_status', 'n/a')}")
    print(f"{OK if s.whatsapp_opener_template else FAIL} opener template: {s.whatsapp_opener_template or 'WHATSAPP_OPENER_TEMPLATE not set'}")
    print(f"{OK if s.pilot_phone else FAIL} PILOT_TEST_PHONE {'set' if s.pilot_phone else 'not set'}; "
          f"allowlist has {len(s.whatsapp_allowlist)} number(s)")
    if s.public_base_url:
        print(f"     register this webhook in Meta: {s.public_base_url.rstrip('/')}/api/whatsapp/webhook")
    if not send:
        return 0
    if not (s.pilot_phone and s.pilot_phone in s.whatsapp_allowlist and s.whatsapp_opener_template):
        print(f"{FAIL} --send-test needs PILOT_TEST_PHONE, that number in WHATSAPP_RECIPIENT_ALLOWLIST and a template")
        return 1
    body = {"messaging_product": "whatsapp", "to": "91" + s.pilot_phone, "type": "template",
            "template": {"name": s.whatsapp_opener_template, "language": {"code": lang or s.whatsapp_template_language or "en_US"}}}
    r = httpx.post(f"{base}/{s.whatsapp_phone_number_id}/messages", headers=h, json=body, timeout=15)
    if r.status_code != 200:
        print(f"{FAIL} send {r.status_code}: {r.json().get('error', {}).get('message', '')[:200]}")
        return 1
    print(f"{OK} accepted by WhatsApp, message id {r.json()['messages'][0]['id'][:24]}... (check your phone)")
    return 0


def twilio(call: bool) -> int:
    s = get_settings()
    if not need({"TWILIO_ACCOUNT_SID": s.twilio_account_sid, "TWILIO_AUTH_TOKEN": s.twilio_auth_token,
                 "TWILIO_FROM_NUMBER": s.twilio_from_number}):
        return 1
    auth = (s.twilio_account_sid, s.twilio_auth_token)
    base = f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}"
    r = httpx.get(f"{base}.json", auth=auth, timeout=15)
    if r.status_code != 200:
        print(f"{FAIL} Twilio {r.status_code}: credentials rejected")
        return 1
    acct = r.json()
    print(f"{OK} account {acct.get('status')} ({acct.get('type')})"
          + ("; trial accounts can only call verified numbers and play a trial notice first" if acct.get("type") == "Trial" else ""))
    nums = httpx.get(f"{base}/IncomingPhoneNumbers.json", auth=auth, params={"PhoneNumber": s.twilio_from_number}, timeout=15)
    owned = nums.status_code == 200 and nums.json().get("incoming_phone_numbers")
    print(f"{OK if owned else FAIL} From number {s.twilio_from_number} {'belongs to this account' if owned else 'not found in this account'}")
    print(f"{OK if s.public_base_url.startswith('https://') else FAIL} PUBLIC_BASE_URL for callbacks: {s.public_base_url or 'not set'}")
    print(f"{OK if s.voice_provider == 'twilio' else FAIL} VOICE_PROVIDER={s.voice_provider} (must be twilio for real calls)")
    if not call:
        return 0
    if not s.pilot_phone:
        print(f"{FAIL} --call-test needs PILOT_TEST_PHONE (your own number)")
        return 1
    from app.services.voice import twiml
    r = httpx.post(f"{base}/Calls.json", auth=auth, timeout=15, data={
        "To": to_e164_india(s.pilot_phone), "From": s.twilio_from_number,
        "Twiml": twiml("This is a test call from N D R Rescue. No action is needed. Goodbye.", "en", None)})
    if r.status_code >= 300:
        print(f"{FAIL} call {r.status_code}: {r.json().get('message', '')[:200]}")
        return 1
    print(f"{OK} call queued by Twilio, sid {r.json().get('sid', '')[:10]}... status {r.json().get('status')} (your phone should ring)")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("service", choices=["claude", "whatsapp", "twilio"])
    ap.add_argument("--send-test", action="store_true", help="whatsapp: send one template message to PILOT_TEST_PHONE")
    ap.add_argument("--template-lang", default="", help="override WHATSAPP_TEMPLATE_LANGUAGE (hello_world: en_US)")
    ap.add_argument("--call-test", action="store_true", help="twilio: place one call to PILOT_TEST_PHONE")
    a = ap.parse_args()
    sys.exit({"claude": claude, "whatsapp": lambda: whatsapp(a.send_test, a.template_lang), "twilio": lambda: twilio(a.call_test)}[a.service]())
