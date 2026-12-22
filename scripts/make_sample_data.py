"""Build the public, PII-free data in data/sample/ from the private challenge pack in data/source/.

- ndr_events.jsonl: SYNTHETIC. Same schema and the same aggregate mix (brand, reason, language,
  city, attempt, COD amount, item) as the pack, sampled with a fixed seed. Every person is fake:
  name "Test Customer NNNN", phone "00000NNNNN" (not a valid Indian mobile number), address
  "House N, Test Street M", pincode drawn from a per-city made-up block. No original record is copied.
- sample_conversations.jsonl: the 300 gold conversations, copied unchanged only after a PII gate
  passes (no phone numbers, emails, or any customer name from the pack). They hold customer
  message text and gold labels, with no customer identity, and are needed for the eval harness.

    python scripts/make_sample_data.py            # fails loudly if the PII gate fails
"""
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC, OUT = ROOT / "data" / "source", ROOT / "data" / "sample"
CITY_PIN_PREFIX = {"Mumbai": "4000", "Delhi": "1100", "Bengaluru": "5600", "Chennai": "6000", "Pune": "4110",
                   "Hyderabad": "5000", "Kolkata": "7000", "Lucknow": "2260", "Patna": "8000", "Jaipur": "3020",
                   "Ahmedabad": "3800", "Coimbatore": "6410", "Madurai": "6250"}
PHONE_RE = re.compile(r"(?<!\d)[6-9]\d{9}(?!\d)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def read(name):
    return [json.loads(line) for line in (SRC / name).read_text(encoding="utf-8").splitlines() if line.strip()]


def weighted(rng, counter):
    keys = list(counter)
    return rng.choices(keys, weights=[counter[k] for k in keys])[0]


def synth_events(events):
    rng = random.Random(20261222)
    dist = {k: Counter(json.dumps(f(e), sort_keys=True) for e in events) for k, f in {
        "brand": lambda e: e["brand"], "reason": lambda e: [e["reason_code"], e["courier_remark"]],
        "lang": lambda e: e["customer"]["preferred_language"], "city": lambda e: e["address"]["city"],
        "attempt": lambda e: e["attempt_no"], "cod": lambda e: e["cod_amount"],
        "item": lambda e: e["items"][0]["name"]}.items()}
    pick = lambda k: json.loads(weighted(rng, dist[k]))  # noqa: E731
    out = []
    for i in range(1, len(events) + 1):
        reason, remark = pick("reason")
        city = pick("city")
        prefix = CITY_PIN_PREFIX.get(city, "1100")
        out.append({
            "ndr_id": f"NDRSYN{i:05d}", "awb": f"DLVSYN{100000 + i}", "brand": pick("brand"),
            "reason_code": reason, "courier_remark": remark, "attempt_no": pick("attempt"),
            "attempted_at": f"2026-12-{10 + i % 12:02d}T{8 + i % 11:02d}:{i % 60:02d}:00.000Z",
            "payment_mode": "COD", "cod_amount": pick("cod"),
            "customer": {"name": f"Test Customer {i:04d}", "phone": f"00000{i:05d}", "preferred_language": pick("lang")},
            "address": {"line1": f"House {rng.randint(1, 400)}, Test Street {rng.randint(1, 60)}", "city": city,
                        "pincode": prefix + f"{rng.randint(1, 99):02d}"},
            "items": [{"sku": f"SKU{rng.randint(1000, 9999)}", "name": pick("item"), "qty": 1}],
        })
    return out


def pii_gate(texts, events):
    names = {e["customer"]["name"] for e in events}
    tokens = {p for n in names for p in n.split() if len(p) > 2}
    blob = "\n".join(texts)
    problems = []
    if PHONE_RE.search(blob):
        problems.append(f"phone-like number: {PHONE_RE.search(blob).group()[:4]}******")
    if EMAIL_RE.search(blob):
        problems.append("email address")
    hit = sorted(t for t in tokens if re.search(rf"\b{re.escape(t)}\b", blob))
    if hit:
        problems.append(f"customer name tokens from the pack: {hit[:10]}")
    for e in events[:]:
        if e["customer"]["phone"] in blob or e["address"]["line1"] in blob:
            problems.append("an original phone or address line")
            break
    return problems


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    events, convs = read("ndr_events.jsonl"), read("sample_conversations.jsonl")
    synth = synth_events(events)
    conv_text = [line for line in (SRC / "sample_conversations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(conv_text) == len(convs)
    problems = pii_gate(conv_text, events)
    synth_problems = pii_gate([json.dumps(e, ensure_ascii=False) for e in synth], events)
    if problems or synth_problems:
        sys.exit(f"PII gate FAILED: conversations={problems} synthetic={synth_problems}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "ndr_events.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in synth), encoding="utf-8", newline="\n")
    (OUT / "sample_conversations.jsonl").write_text("".join(t + "\n" for t in conv_text), encoding="utf-8", newline="\n")
    print(f"PII gate passed. Wrote {len(synth)} synthetic NDR events and {len(convs)} gold conversations to {OUT}")


if __name__ == "__main__":
    main()
