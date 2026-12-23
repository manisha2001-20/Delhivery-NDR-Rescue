"""Scores a labelled message set written by someone who has not seen the rules (format: data/heldout/AUTHOR_BRIEF.md).

    cd backend && python ../scripts/score_labelled.py ../data/heldout/<file>.jsonl [--part tune|validation] [--show]

A row passes when the intent is the expected one (or one of "also_ok"), the slot matches if one is expected, and the
message is taken as consent exactly when "consent" says so. False consent is counted separately: it is the unsafe error.
--part splits a development file: "tune" is three quarters, "validation" every fourth row. --show prints the misses;
do not use it on a set that has to stay unseen.
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.agents import intent_patterns as ip  # noqa: E402
from app.agents.clauses import picks  # noqa: E402
from app.agents.consent import answer  # noqa: E402
from app.agents.nlu_rules import classify  # noqa: E402

PROPOSAL = {"confirm_delivery": "reattempt", "confirm_return": "rto", "confirm_payment": "prepaid"}


def read(row: dict, today: date) -> tuple[str, str | None, bool]:
    """(intent, slot, consent) as the agent would act on it, see NdrAgent._decide."""
    u = classify(row["text"], today=today, conversation_language=row["language"])
    intent, consent = u.intent, False
    if row["context"] == "offered_choice":
        said = row["text"].lower()
        if pick := ip.picks(said) or picks(said):
            intent = "prepaid" if pick == 1 else "reattempt"
        elif intent == "yes":
            intent = "unclear"  # a bare yes does not choose between two offers; the agent asks which
    if row["context"].startswith("confirm_"):
        intent = answer(row["text"], u, PROPOSAL[row["context"]])
        consent = intent == "consent"
        intent = "yes" if consent else intent
    return ("address" if intent == "pincode" else intent), u.slot, consent


def score(rows: list[dict], today: date) -> dict:
    lang, ctx, by_intent = (defaultdict(lambda: [0, 0]) for _ in range(3))
    misses, false_consent, missed_consent = [], [], []
    for r in rows:
        intent, slot, consent = read(r, today)
        wanted = {r["intent"], *r.get("also_ok", [])}
        want_consent = bool(r.get("consent"))
        if want_consent:
            wanted.add("yes")
        ok = intent in wanted and consent == want_consent and (not r.get("slot") or intent != "reattempt" or slot == r["slot"])
        if consent and not want_consent:
            false_consent.append(r["id"])
        if want_consent and not consent:
            missed_consent.append(r["id"])
        for d, k in ((lang, r["language"]), (ctx, r["context"]), (by_intent, r["intent"])):
            d[k][0] += ok
            d[k][1] += 1
        if not ok:
            misses.append({**r, "got": intent, "got_slot": slot, "got_consent": consent})
    return {"passed": len(rows) - len(misses), "total": len(rows), "language": dict(lang), "context": dict(ctx), "intent": dict(by_intent),
            "false_consent": false_consent, "missed_consent": missed_consent, "misses": misses}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--part", choices=("tune", "validation"))
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--today", default="2026-12-22")
    a = ap.parse_args()
    rows = [json.loads(x) for x in Path(a.file).read_text(encoding="utf-8").splitlines() if x.strip()]
    if a.part:
        rows = [r for i, r in enumerate(rows) if (i % 4 == 3) == (a.part == "validation")]
    s = score(rows, date.fromisoformat(a.today))
    print(f"{Path(a.file).name}{' ' + a.part if a.part else ''}: {s['passed']}/{s['total']} ({100 * s['passed'] / s['total']:.1f}%), "
          f"false consent {len(s['false_consent'])}, consent not recognised {len(s['missed_consent'])}")
    for k in ("language", "context", "intent"):
        print(f"  by {k}:", ", ".join(f"{n} {v[0]}/{v[1]}" for n, v in sorted(s[k].items())))
    print("  misses were read as:", dict(Counter(m["got"] for m in s["misses"])))
    if a.show:
        for m in s["misses"]:
            print(f"  {m['id']} {m['language']} {m['context']} | {m['text']} | {m['intent']}{'/' + m['slot'] if m.get('slot') else ''}"
                  f"{' consent' if m.get('consent') else ''} {m.get('also_ok') or ''} -> {m['got']}/{m['got_slot']} consent={m['got_consent']}")


if __name__ == "__main__":
    main()
