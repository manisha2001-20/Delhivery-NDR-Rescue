"""One simulated conversation for every eligible NDR, in a local database, against its own account of the TMS sandbox.

    python scripts/demo_coverage.py --new-account     # once: opens a free sandbox account, keeps its key in backend/.env.coverage
    python scripts/demo_coverage.py                   # dry run: imports the NDRs and shows the plan, starts no conversation
    python scripts/demo_coverage.py --apply           # about an hour for 2,000 NDRs: the sandbox allows 30 calls a minute
    python scripts/demo_coverage.py --report          # counts and link checks, writes nothing

It can be stopped and started again: it goes on where it stopped and adds nothing twice. It refuses a database on another computer
and the TMS key of the deployed console (.env): simulated customers must not change what production shows. See
backend/app/services/coverage.py for what is simulated and what is not.
"""
import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
KEY_FILE = ROOT / "backend" / ".env.coverage"


def _value(path: Path, name: str) -> str:
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip("\"'")
    return ""


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", default=f"sqlite:///{(ROOT / 'backend' / 'demo_coverage.db').as_posix()}")
    ap.add_argument("--limit", type=int)
    mode = ap.add_mutually_exclusive_group()
    for m in ("--new-account", "--apply", "--report"):
        mode.add_argument(m, action="store_true")
    a = ap.parse_args()

    from sqlalchemy.engine import make_url
    if make_url(a.database_url).host not in (None, "", "localhost", "127.0.0.1", "::1"):
        print("refused: this database is not on this computer")
        return 2
    if a.new_account:
        if KEY_FILE.exists():
            print(f"{KEY_FILE.name} exists already: nothing done")
            return 0
        from app.integrations.tms.client import create_tenant
        t = asyncio.run(create_tenant("isolated-check"))
        KEY_FILE.write_text(f"TMS_API_KEY={t['api_key']}\n", encoding="utf-8")
        print(f"opened a sandbox account with {t.get('ndr_events')} NDR events; key kept in backend/{KEY_FILE.name} (not in Git)")
        return 0
    key = _value(KEY_FILE, "TMS_API_KEY")
    if not key:
        print("refused: run --new-account first")
        return 2
    if key == _value(ROOT / ".env", "TMS_API_KEY"):
        print("refused: this is the TMS account of the deployed console")
        return 2
    os.environ.update(DATABASE_URL=a.database_url, TMS_API_KEY=key, VOICE_PROVIDER="none", LLM_PROVIDER="none", WHATSAPP_ACCESS_TOKEN="",
                      ENABLE_BACKGROUND_JOBS="false", AUTO_CONTACT_NEW_NDRS="false")
    if not a.report:
        import subprocess
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT / "backend", check=True, capture_output=True)

    from app.database.session import SessionLocal
    from app.services import conversations as convs
    from app.services import coverage, workflow
    from app.services.tenants import console_tenant, make_client

    started = time.time()

    def progress(r) -> None:
        n = r.created + r.finished_now
        if n % 50 == 0:
            print(f"{time.strftime('%H:%M:%S')} {n} conversations after {(time.time() - started) / 60:.0f} min: {dict(r.results)}", flush=True)

    async def go(db):
        async with make_client(key) as client:
            rep = await coverage.run(db, console_tenant(db), client, apply=a.apply, limit=a.limit, progress=progress)
        if a.apply:
            print("writes that were unsure and went through now:", await convs.retry_pending_actions(db, make_client))
        return rep

    with SessionLocal() as db:
        if not a.report:
            rep = asyncio.run(go(db))
            print(f"open NDRs in the TMS {rep.seen}, already there {rep.already_there}, created {rep.created}, finished now {rep.finished_now}")
            print("skipped:", dict(rep.skipped) or "none")
            print("simulated customers:", dict(rep.customers))
            if not a.apply:
                print("dry run: no conversation was started. Add --apply.")
                return 0
            print("results:", dict(rep.results))
            for u in rep.unexpected:
                print("ended differently than this customer wanted:", u)
        s = workflow.summary(db)
        print(json.dumps(s.get("coverage", s), indent=1))
        return 1 if any(s["links"].values()) else 0


if __name__ == "__main__":
    sys.exit(main())
