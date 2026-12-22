"""Offline evaluation: replays all 300 gold conversations end to end and scores a held-out phrasing set.

    cd backend && python ../scripts/run_eval.py [--llm] [--today 2026-12-22] [--out ../eval_reports]

The 300 samples are scored on outcome + TMS writes (see app/services/evaluation.py). The held-out set
(data/heldout/phrasings.jsonl) was written separately and never used to tune the rules; it measures
single-message intent/slot understanding on unseen wording. Both numbers are printed as measured.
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

from app.agents.nlu_rules import classify  # noqa: E402
from app.services.evaluation import run_offline  # noqa: E402

HELDOUT = ROOT / "data" / "heldout" / "phrasings.jsonl"


def heldout(today: date) -> dict:
    rows = [json.loads(line) for line in HELDOUT.read_text(encoding="utf-8").splitlines() if line.strip()]
    per_lang: dict = defaultdict(lambda: [0, 0])
    misses, confusion = [], Counter()
    for r in rows:
        u = classify(r["text"], today=today)
        ok = u.intent == r["intent"] and (not r.get("slot") or u.slot == r["slot"])
        per_lang[r["language"]][0] += ok
        per_lang[r["language"]][1] += 1
        confusion[(r["intent"], u.intent)] += 1
        if not ok:
            misses.append({"id": r["id"], "text": r["text"], "expected": r["intent"], "expected_slot": r.get("slot"),
                           "got": u.intent, "got_slot": u.slot})
    passed = sum(v[0] for v in per_lang.values())
    return {"total": len(rows), "passed": passed, "accuracy": round(100 * passed / len(rows), 1),
            "per_language": {k: {"n": v[1], "accuracy": round(100 * v[0] / v[1], 1)} for k, v in per_lang.items()},
            "misses": misses}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", action="store_true", help="use the LLM fallback for unclear messages (needs ANTHROPIC_API_KEY)")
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
    ho = heldout(today)
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "today": a.today, "gold_300": summary, "heldout": ho}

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
    print(f"   LLM cost: ${summary['llm_cost_usd']}  per rescue: Rs {summary['llm_cost_inr_per_rescue']}")
    print(f"Held-out phrasings : {ho['passed']}/{ho['total']} ({ho['accuracy']}%) single-message intent+slot")
    for k, v in sorted(ho["per_language"].items()):
        print(f"   {k:<9} {v['accuracy']:>5}%  (n={v['n']})")
    for m in ho["misses"]:
        print(f"   MISS {m['id']} [{m['expected']}/{m['expected_slot']} -> {m['got']}/{m['got_slot']}] {m['text']}")
    print(f"Report written to {out / f'eval-{stamp}.json'}")


if __name__ == "__main__":
    main()
