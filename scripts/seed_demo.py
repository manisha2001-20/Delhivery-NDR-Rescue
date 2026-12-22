"""Populate a running console with real sandbox activity, through its public API only.

Creates sandbox NDRs in the TMS, then plays the customer for each through the simulator endpoint,
which runs the production agent + TMS write-back path. Nothing is faked: every resolution you see
in the dashboard was confirmed by the TMS sandbox.

    python scripts/seed_demo.py --api http://localhost:8000 --token $OPS_TOKEN [--sync]
"""
import argparse
import json
import sys
import time
import urllib.request

SCRIPTS = [
    ("CUSTOMER_NOT_REACHABLE", "hi", ["kal shaam ko bhej do", "haan sahi hai"]),
    ("CUSTOMER_NOT_REACHABLE", "hi", ["माफ़ कीजिए, फ़ोन बंद था। परसों सुबह भेज दीजिए।", "हाँ, सही है"]),
    ("ADDRESS_ISSUE", "en", ["Flat 9, Rose Villa, Baner Road, near Balewadi bus stop, pincode 41104", "sorry, 411045", "yes"]),
    ("ADDRESS_ISSUE", "ta", ["முகவரி தவறு. வீடு எண் 12, காந்தி தெரு, பள்ளி அருகில், 600041", "ஆம், சரி"]),
    ("COD_NOT_READY", "en", ["I can pay online, send the link", "yes"]),
    ("COD_NOT_READY", "hi", ["Cash nahi tha abhi"]),
    ("FUTURE_DELIVERY_REQUESTED", "en", ["I'm out of town, deliver on Thursday afternoon", "Yes, correct"]),
    ("CUSTOMER_REFUSED", "ta", ["தள்ளுபடி கொடுத்தால் வாங்குகிறேன்."]),
    ("CUSTOMER_REFUSED", "en", ["I never ordered this. Cancel it.", "Yes, correct"]),
    ("CUSTOMER_NOT_REACHABLE", "en", ["Can you recommend a good phone?"]),
    ("FUTURE_DELIVERY_REQUESTED", "en", ["STOP"]),
    ("CUSTOMER_NOT_REACHABLE", "en", None),  # stays silent: one reminder, then hand-off
]


def call(api, token, method, path, body=None):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    req = urllib.request.Request(api + path, data=data, method=method,
                                 headers={"Content-Type": "application/json; charset=utf-8", "X-Ops-Token": token})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode("utf-8"))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--token", required=True)
    ap.add_argument("--sync", action="store_true", help="also import open NDRs from the TMS (without contacting them)")
    a = ap.parse_args()
    if a.sync:
        print("sync:", call(a.api, a.token, "POST", "/api/sync?contact_new=false"))
    for reason, lang, turns in SCRIPTS:
        r = call(a.api, a.token, "POST", "/api/sandbox/ndr", {"reason_code": reason, "language": lang})
        cid = r["conversation_id"]
        out = {"state": "?", "outcome": None}
        if turns is None:
            for _ in range(2):
                out = call(a.api, a.token, "POST", f"/api/conversations/{cid}/simulate/silence")
        for t in turns or []:
            out = call(a.api, a.token, "POST", f"/api/conversations/{cid}/simulate/customer", {"text": t})
        print(f"{r['awb']:<16} {reason:<26} {lang:<3} -> {out['state']} / {out['outcome']}")
    if a.sync:
        while call(a.api, a.token, "GET", "/api/sync/status")["running"]:
            time.sleep(2)
        print("sync finished:", call(a.api, a.token, "GET", "/api/sync/status")["last_result"])


if __name__ == "__main__":
    main()
