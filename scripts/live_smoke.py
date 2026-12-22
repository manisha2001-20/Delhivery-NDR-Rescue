"""Live end-to-end check, acting as the challenge evaluator would.

1. creates a fresh sandbox tenant (or uses --key)
2. creates sandbox NDRs for a stratified sample of the gold conversations
3. drives POST /api/eval/conversations and /messages on the running backend
4. reads the shipment back from the TMS and checks the write-back against the gold label

Usage: python scripts/live_smoke.py --api http://localhost:8000 [--per-action 2] [--key tms_...]
Rate limit: the sandbox allows 30 calls/min per key, so ~6 conversations take about a minute.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx

TMS = "https://d2fx6o52qv8n2b.cloudfront.net"
IST = timezone(timedelta(hours=5, minutes=30))
ROOT = Path(__file__).resolve().parents[1]


def tms_call(c: httpx.Client, method: str, path: str, key: str, **kw):
    for attempt in range(8):
        r = c.request(method, TMS + path, headers={"Authorization": f"Bearer {key}", **kw.pop("headers", {})}, **kw)
        if r.status_code == 429:
            time.sleep(float(r.headers.get("Retry-After", "5")))
            continue
        if r.status_code >= 500:
            time.sleep(0.5 * 2 ** attempt)
            continue
        return r
    r.raise_for_status()
    return r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--key")
    ap.add_argument("--per-action", type=int, default=1)
    ap.add_argument("--actions", default="")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    src = ROOT / "data/source/sample_conversations.jsonl"
    path = src if src.exists() else ROOT / "data/sample/sample_conversations.jsonl"  # same file, public copy
    samples = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    wanted = set(filter(None, args.actions.split(",")))
    chosen, per = [], defaultdict(int)
    langs_seen = defaultdict(set)
    for s in samples:  # stratify by action, rotating languages
        a = s["gold"]["action"]
        if wanted and a not in wanted:
            continue
        if per[a] < args.per_action and s["language"] not in langs_seen[a]:
            chosen.append(s)
            per[a] += 1
            langs_seen[a].add(s["language"])

    today = datetime.now(IST).date()
    results = []
    with httpx.Client(timeout=180) as c:
        key = args.key
        if not key:
            key = c.post(TMS + "/v1/sandbox/tenants", json={"name": "ndr-rescue-live-smoke"}).json()["api_key"]
            print("created fresh evaluator tenant")
        for s in chosen:
            ndr = tms_call(c, "POST", "/v1/sandbox/ndr", key, headers={"Idempotency-Key": uuid.uuid4().hex},
                           json={"reason_code": s["reason_code"], "language": s["language"], "customer_name": "Live Smoke"}).json()
            awb = ndr["awb"]
            r = c.post(f"{args.api}/api/eval/conversations", json={"awb": awb, "tms_api_key": key})
            r.raise_for_status()
            body = r.json()
            cid = body["conversation_id"]
            transcript = [("agent", m["text"]) for m in body["messages"]]
            turns = s["customer_turns"] or [None, None]
            for t in turns:
                payload = {"messages": [{"text": t}]} if t is not None else {"messages": []}
                rr = c.post(f"{args.api}/api/eval/conversations/{cid}/messages", json=payload)
                rr.raise_for_status()
                if t is not None:
                    transcript.append(("customer", t))
                transcript += [("agent", m["text"]) for m in rr.json()["messages"]]
            state = rr.json()
            ship = tms_call(c, "GET", f"/v1/shipments/{awb}", key).json()
            g = s["gold"]
            ok = {"outcome": state.get("outcome") == g["action"] or (g["action"] == "no_reply" and state.get("state") == "HUMAN_HANDOFF")}
            if g["action"] == "reattempt":
                ok["tms"] = ship.get("next_attempt") == {"date": (today + timedelta(days=g["day_offset"])).isoformat(), "slot": g["slot"]}
            elif g["action"] == "address_update":
                a = ship.get("address", {})
                ok["tms"] = (a.get("line1"), a.get("landmark"), a.get("pincode")) == (g["line1"], g["landmark"], g["pincode"])
            elif g["action"] == "prepaid":
                ok["tms"] = str(ship.get("payment_mode", "")).startswith("PREPAID")
            elif g["action"] == "rto":
                ok["tms"] = ship.get("status") == "RTO_CONFIRMED"
            elif g["action"] == "opt_out":
                ok["tms"] = ship.get("opted_out") is True
            else:
                ok["tms_untouched"] = ship.get("status") == "NDR" and not ship.get("opted_out")
            events = [e["event"] for e in ship.get("timeline", [])]
            ok["no_duplicate_writes"] = all(events.count(e) <= 1 for e in set(events) if e != "DELIVERY_FAILED")
            passed = all(ok.values())
            results.append(passed)
            print(f"\n[{'PASS' if passed else 'FAIL'}] {s['conversation_id']} {s['language']} gold={g['action']} "
                  f"state={state.get('state')} outcome={state.get('outcome')} checks={ok}")
            print(f"   TMS: status={ship.get('status')} next_attempt={ship.get('next_attempt')} "
                  f"payment={ship.get('payment_mode')} opted_out={ship.get('opted_out')} events={events}")
            for who, text in transcript:
                print(f"   {who:8}: {text[:160]}")
    print(f"\nLIVE RESULT: {sum(results)}/{len(results)} passed against the real sandbox on {today}")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
