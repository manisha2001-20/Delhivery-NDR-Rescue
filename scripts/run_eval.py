"""Offline evaluation: replays all 300 gold conversations end to end and scores a held-out phrasing set.

    cd backend && python ../scripts/run_eval.py [--llm] [--today 2026-12-22] [--out ../eval_reports]

The 300 samples are scored on outcome + TMS writes (see app/services/evaluation.py). Five phrasing sets measure
single-message intent/slot understanding:
- Regression: phrasings.jsonl (48), phrasings_v2.jsonl (60) and phrasings_v3.jsonl (40). Their misses were used to
  improve the rules on 23 Dec 2026, so they must pass and say nothing about unseen wording.
- Development: phrasings_v4.jsonl, 37 of 60 rows. Its misses are used to improve the rules. The other 23 rows shaped
  the consent rule or resemble an example written in the same round, and are not scored.
- Former holdout: phrasings_v5.jsonl (60). Unseen it scored 53/60; its misses were used afterwards, so it is a
  development set. The unseen estimate is data/heldout/independent_v18.jsonl, see score_labelled.py. Do not tune on it.
Where a row lists several intents, each is acceptable. "consent": false marks a message that must not confirm a write.
"""
import argparse
import asyncio
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.agents.consent import confirms  # noqa: E402
from app.agents.nlu_rules import classify  # noqa: E402
from app.services.evaluation import run_offline  # noqa: E402

HELDOUT = ROOT / "data" / "heldout" / "phrasings.jsonl"
HELDOUT_V2 = ROOT / "data" / "heldout" / "phrasings_v2.jsonl"
HELDOUT_V3 = ROOT / "data" / "heldout" / "phrasings_v3.jsonl"
EXPOSED = ROOT / "data" / "heldout" / "phrasings_v4.jsonl"
HOLDOUT = ROOT / "data" / "heldout" / "phrasings_v5.jsonl"
# Rows of set 4 that are not scored: x50-x54 shaped the consent rule; the others share at least 55% of their word
# sequence with an example in the rules or tests of the same round. Hits and misses were excluded alike.
EXPOSED_ROWS = {f"x{n:02d}" for n in (4, 7, 8, 13, 15, 17, 19, 24, 27, 30, 38, 43, 45, 46, 47, 48, 50, 51, 52, 53, 54, 55, 59)}


PROPOSALS = {"reattempt": "reattempt", "rto": "refuse", "prepaid": "prepaid", "address_update": "address"}


def heldout(today: date, path: Path = HELDOUT) -> dict:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if path == EXPOSED:
        rows = [r for r in rows if r["id"] not in EXPOSED_ROWS]
    per_lang: dict = defaultdict(lambda: [0, 0])
    misses, confusion, unsafe = [], Counter(), 0
    for r in rows:
        u = classify(r["text"], today=today)
        wanted = r["intent"] if isinstance(r["intent"], list) else [r["intent"]]
        ok = u.intent in wanted and (not r.get("slot") or u.slot == r["slot"])
        # the agent's own consent check, against every kind of proposal the message is not itself a request for
        said_yes = any(confirms(r["text"], p) for p, own in PROPOSALS.items() if own not in wanted)
        false_consent = ("consent" in u.flags or said_yes) and (r.get("consent") is False or "yes" not in wanted)
        ok = ok and not false_consent
        unsafe += false_consent
        per_lang[r["language"]][0] += ok
        per_lang[r["language"]][1] += 1
        confusion[(wanted[0], u.intent)] += 1
        if not ok:
            misses.append({"id": r["id"], "text": r["text"], "expected": r["intent"], "expected_slot": r.get("slot"),
                           "got": u.intent, "got_slot": u.slot})
    passed = sum(v[0] for v in per_lang.values())
    return {"total": len(rows), "passed": passed, "accuracy": round(100 * passed / len(rows), 1),
            "per_language": {k: {"n": v[1], "accuracy": round(100 * v[0] / v[1], 1)} for k, v in per_lang.items()},
            "false_consent": unsafe, "misses": misses}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="use the LLM fallback for unclear messages (needs ANTHROPIC_API_KEY)")
    ap.add_argument("--holdout", action="store_true",
                    help="no longer needed: set 5 is a development set and always scored")
    ap.add_argument("--today", default="2026-12-22", help="pin 'today' so relative dates are reproducible")
    ap.add_argument("--out", default=str(ROOT / "eval_reports"))
    a = ap.parse_args()
    today = date.fromisoformat(a.today)

    provider = None
    if a.llm:
        from app.agents.llm import get_provider
        provider = get_provider()
        if provider is None:
            sys.exit("--llm needs ANTHROPIC_API_KEY")
    summary, _ = asyncio.run(run_offline(provider=provider, today=today))
    # sets 2 to 5 are private: a public clone has only set 1
    ho, ho2, ho3, ho4, ho5 = (heldout(today, p) if p.exists() else None for p in (HELDOUT, HELDOUT_V2, HELDOUT_V3, EXPOSED, HOLDOUT))
    for h in (ho4, ho5):
        if h:
            h["misses"] = [m["id"] for m in h["misses"]]
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "today": a.today, "gold_300": summary, "heldout": ho, "heldout_v2": ho2, "heldout_v3": ho3, "development_v4": ho4, "development_v5": ho5}

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (out / f"eval-{stamp}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Gold conversations : {summary['passed']}/{summary['total']} fully correct ({summary['overall_accuracy']}%), "
          f"outcome accuracy {summary['outcome_accuracy']}%  [NLU: {summary['nlu']}]")
    for k, v in sorted(summary["per_language"].items()):
        print(f"   {k:<9} {v['accuracy']:>5}%  (n={v['n']})")
    weak = {k: v for k, v in summary["checks"].items() if v["rate"] < 100}
    print("   checks below 100%:", weak or "none")
    if summary["llm_calls"]:
        print(f"   LLM cost: ${summary['llm_cost_usd']} for {summary['llm_calls']} calls, per rescue: Rs {summary['llm_cost_inr_per_rescue']}")
    else:
        print(f"   LLM cost: no paid model was called, so there is no cost to divide by the {summary['rescued']} rescues; messages and hosting are not counted")
    print(f"Phrasing set 1 (regression) : {ho['passed']}/{ho['total']} ({ho['accuracy']}%) single-message intent+slot")
    for k, v in sorted(ho["per_language"].items()):
        print(f"   {k:<9} {v['accuracy']:>5}%  (n={v['n']})")
    for m in ho["misses"]:
        print(f"   MISS {m['id']} [{m['expected']}/{m['expected_slot']} -> {m['got']}/{m['got_slot']}] {m['text']}")
    for n, h in ((2, ho2), (3, ho3)):
        if h is None:
            print(f"Phrasing set {n} : not in this copy (private)")
            continue
        print(f"Phrasing set {n} (regression) : {h['passed']}/{h['total']} ({h['accuracy']}%)")
        for m in h["misses"]:
            print(f"   MISS {m['id']} [{m['expected']}/{m['expected_slot']} -> {m['got']}/{m['got_slot']}] {m['text']}")
    for label, h in (("Phrasing set 4 (development; 37 of 60 rows)", ho4), ("Phrasing set 5 (development; was the holdout, 53/60 unseen)", ho5)):
        if h is None:
            print(f"{label} : not in this copy (private)")
            continue
        print(f"{label} : {h['passed']}/{h['total']} ({h['accuracy']}%), false consent: {h['false_consent']}")
        for k, v in sorted(h["per_language"].items()):
            print(f"   {k:<9} {v['accuracy']:>5}%  (n={v['n']})")
        print("   missed ids:", ", ".join(h["misses"]) or "none")
    print(f"Report written to {out / f'eval-{stamp}.json'}")


if __name__ == "__main__":
    main()
