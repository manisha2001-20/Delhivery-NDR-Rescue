"""An evaluation run lives in one process. On 26 December one stayed "running" on the live site: the run had held up every other
request, health check included, and had ended with the process."""
import asyncio
import time
from datetime import date

from app.api import routes_ops
from app.database.session import SessionLocal
from app.models.entities import EvalResult, EvalRun
from app.services import evaluation
from tests.conftest import OPS


def record(status, **kw):
    db = SessionLocal()
    r = EvalRun(mode="offline", nlu="rules", status=status, **kw)
    db.add(r); db.commit()
    i = r.id
    db.close()
    return i


def test_a_run_whose_process_is_gone_is_not_shown_as_running(api):
    i = record("running")
    r = api.get(f"/api/eval/runs/{i}").json()
    assert (r["status"], r["summary"], r["results"]) == ("interrupted", None, [])
    assert [x["status"] for x in api.get("/api/eval/runs").json()] == ["interrupted"]
    db = SessionLocal()
    assert db.get(EvalRun, i).status == "running"  # reading changes no record
    db.close()


def test_a_failed_run_has_no_figures_and_a_finished_one_keeps_them(api):
    bad, good = record("failed", summary={"error": "ValueError"}), record("finished", summary={"overall_accuracy": 84.3}, total=300, passed=253)
    failed = api.get(f"/api/eval/runs/{bad}").json()
    assert failed["summary"] is None and failed["error"] == "ValueError"
    assert api.get(f"/api/eval/runs/{good}").json()["summary"] == {"overall_accuracy": 84.3}


def test_a_second_click_joins_the_run_and_the_server_keeps_answering(api, monkeypatch):
    real = evaluation.run_offline
    monkeypatch.setattr(evaluation, "run_offline", lambda **kw: real(evaluation.load_samples()[:60], today=date(2026, 12, 22), **kw))
    first = api.post("/api/eval/runs", headers=OPS).json()
    second = api.post("/api/eval/runs", headers=OPS).json()
    assert second == first
    answered, end = 0, time.monotonic() + 60
    while (r := api.get(f"/api/eval/runs/{first['id']}", headers=OPS).json())["status"] == "running":
        answered += 1
        assert time.monotonic() < end
        time.sleep(0.05)
    assert answered >= 5, "the server did not answer while the evaluation ran"
    assert r["status"] == "finished" and r["summary"]["passed"] == r["summary"]["total"] == 60 == len(r["results"])
    assert not routes_ops._evaluating
    db = SessionLocal()
    assert (db.query(EvalRun).count(), db.query(EvalResult).count()) == (1, 60)
    db.close()
    assert api.post("/api/eval/runs", headers=OPS).json()["id"] != first["id"]  # afterwards a new one may start
    end = time.monotonic() + 60
    while routes_ops._evaluating and time.monotonic() < end:
        time.sleep(0.05)


def test_the_pauses_change_no_result():
    samples = evaluation.load_samples()[:20]
    a, b = (asyncio.run(evaluation.run_offline(samples, today=date(2026, 12, 22), considerate=c)) for c in (False, True))
    assert a[0] == b[0] and [r.transcript for r in a[1]] == [r.transcript for r in b[1]]


def test_a_run_that_breaks_frees_the_way_for_the_next(api, monkeypatch):
    async def broken(**kw):
        raise ValueError("x")
    monkeypatch.setattr(evaluation, "run_offline", broken)
    i = api.post("/api/eval/runs", headers=OPS).json()["id"]
    end = time.monotonic() + 20
    while api.get(f"/api/eval/runs/{i}", headers=OPS).json()["status"] == "running" and time.monotonic() < end:
        time.sleep(0.05)
    assert api.get(f"/api/eval/runs/{i}").json()["status"] == "failed" and not routes_ops._evaluating
