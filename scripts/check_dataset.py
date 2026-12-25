"""Is the original NDR dataset whole, and is every one of its events in a console? Read only: it sends GET requests, nothing else.

    python scripts/check_dataset.py                                   # the file alone
    python scripts/check_dataset.py --api http://localhost:8000       # and compare every event with that console

The sandbox gives each key its own copy of the dataset, with its own AWB prefix and fresh times. Row n is compared with the record of
the same number, on brand, reason, remark, attempt, payment, amount, city and language.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("brand", "reason_code", "courier_remark", "attempt_no", "payment_mode", "cod_amount")


def check_file(path: Path) -> list[dict]:
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    empty: Counter = Counter()
    for r in rows:
        flat = {**r, **{f"customer.{k}": v for k, v in r["customer"].items()}, **{f"address.{k}": v for k, v in r["address"].items()}}
        empty.update(k for k, v in flat.items() if v in (None, "", []))
    print(f"file {path.relative_to(ROOT).as_posix()}: {len(rows)} rows, {len({r['awb'] for r in rows})} unique AWBs, "
          f"{len({r['ndr_id'] for r in rows})} unique NDR ids")
    print(f"  columns: {', '.join(rows[0])}")
    print(f"  empty values: {dict(empty) or 'none'}")
    return rows


def check_api(api: str, rows: list[dict]) -> bool:
    items, page = [], 1
    with httpx.Client(base_url=api, timeout=90) as c:
        while True:
            d = c.get("/api/shipments", params={"page": page, "page_size": 200}).raise_for_status().json()
            items += d["items"]
            if not d["items"] or len(items) >= d["total"]:
                break
            page += 1
    by_no = {}
    for i in items:
        m = re.fullmatch(r"DLV(.+)(10[01]\d{3})", i["awb"])
        n = re.fullmatch(r"NDR(.+)(\d{5})", i["ndr_id"])
        if m and n and m[1] == n[1] and i.get("origin", "dataset") == "dataset":
            by_no.setdefault(int(m[2]), i)
    missing, different = [], []
    for r in rows:
        i = by_no.get(int(r["awb"][-6:]))
        if i is None:
            missing.append(r["awb"])
        elif any(i[k] != r[k] for k in FIELDS) or i["city"] != r["address"]["city"] \
                or (not i["conversation_id"] and i["language"] != (r["customer"].get("preferred_language") or "unknown")):
            different.append(r["awb"])
    print(f"console {api}: {len(items)} NDR events, {len({i['awb'] for i in items})} unique AWBs, by source "
          f"{dict(Counter(i.get('origin', 'not reported') for i in items))}")
    print(f"  dataset events found {len(rows) - len(missing)} of {len(rows)}; missing {missing or 'none'}; different content {different or 'none'}")
    return not missing and not different and len(items) == len({i["awb"] for i in items})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api")
    a = ap.parse_args()
    src = ROOT / "data/source/ndr_events.jsonl"
    if not src.exists():
        print("The original dataset is not on this computer (it holds customer data and is not published).")
        if a.api:
            print("A console cannot be compared without it.")
            return 2
        src = ROOT / "data/sample/ndr_events.jsonl"
    rows = check_file(src)
    ok = len(rows) == len({r["awb"] for r in rows}) == len({r["ndr_id"] for r in rows}) == 2000
    return 0 if ok and (not a.api or check_api(a.api.rstrip("/"), rows)) else 1


if __name__ == "__main__":
    sys.exit(main())
