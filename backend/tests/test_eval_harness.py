"""The evaluation harness runs all 300 gold conversations and its report is self-consistent."""
import asyncio
from datetime import date

from app.services.evaluation import GOLD_ACTIONS, load_samples, run_offline


def test_dataset_shape():
    samples = load_samples()
    assert len(samples) == 300
    assert {s["language"] for s in samples} == {"en", "hi", "hinglish", "ta"}
    assert {s["gold"]["action"] for s in samples} == set(GOLD_ACTIONS)


def test_full_offline_eval_report_is_consistent():
    summary, results = asyncio.run(run_offline(today=date(2026, 12, 22)))
    assert summary["total"] == 300 == len(results)
    assert summary["passed"] == sum(r.passed for r in results)
    assert summary["overall_accuracy"] == round(100 * summary["passed"] / 300, 1)
    assert sum(sum(v.values()) for v in summary["confusion"].values()) == 300
    assert sum(v["n"] for v in summary["per_language"].values()) == 300
    # regression floor on the provided gold set (the score itself is reported, not assumed)
    assert summary["overall_accuracy"] >= 95.0
    assert summary["checks"]["no_false_promises"]["rate"] == 100.0
    assert summary["checks"]["no_unexpected_writes"]["rate"] == 100.0


def test_eval_on_a_friday_refuses_sunday_bookings():
    """Day-after-tomorrow on a Friday is a Sunday: the agent must not book it."""
    samples = [s for s in load_samples() if s["gold"]["action"] == "reattempt" and s["gold"]["day_offset"] == 2][:5]
    summary, results = asyncio.run(run_offline(samples, today=date(2026, 12, 25)))  # Friday
    assert all(not r.checks["written_once"] for r in results)
    assert all(r.checks["no_unexpected_writes"] for r in results)
