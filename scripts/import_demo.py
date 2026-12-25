"""Import the labelled demo conversations into a console database (see backend/app/services/demo.py for what they are).

    python scripts/import_demo.py --database-url sqlite:///./demo_console.db              # shows the plan, writes nothing
    python scripts/import_demo.py --database-url ... --apply                              # imports; a second run adds nothing
    python scripts/import_demo.py --database-url ... --remove                             # takes the demo records out again

The URL may also come from DEMO_DATABASE_URL, so that a password does not end up in the shell history. A database on
another computer is refused unless --allow-remote is given. The script never contacts the TMS, WhatsApp or a phone.
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database-url", default=os.environ.get("DEMO_DATABASE_URL"))
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--remove", action="store_true")
    ap.add_argument("--allow-remote", action="store_true")
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    if not a.database_url:
        ap.error("--database-url or DEMO_DATABASE_URL is required")
    from sqlalchemy import create_engine, inspect
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import sessionmaker

    url = a.database_url
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            url = "postgresql+psycopg://" + url[len(old):]
    host = make_url(url).host
    if host not in (None, "", "localhost", "127.0.0.1", "::1") and not a.allow_remote:
        print(f"refused: {host} is not this computer (use --allow-remote after approval)")
        return 2
    from app.services import demo

    engine = create_engine(url)
    if not inspect(engine).has_table("conversations"):
        print("refused: this database has no console tables; start the API once so that the migrations run")
        return 2
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        print("before:", json.dumps(demo.census(db)))
        if a.remove:
            print("removed demo records:", demo.remove_demo(db))
        else:
            rep = asyncio.run(demo.import_demo(db, demo.load_demo(), apply=a.apply, limit=a.limit))
            print(f"planned {rep.planned}, already there {rep.already_there}, created {rep.created}")
            if not a.apply:
                print("dry run: nothing was written. Add --apply to import.")
                return 0
            print("results:", dict(rep.outcomes))
            for p in rep.problems:
                print("NOT IMPORTED (unexpected result):", p)
            if rep.problems:
                return 1
        after = demo.census(db)
        print("after: ", json.dumps(after))
        return 1 if after["duplicate_awbs"] or after["shipments_without_ndr"] or after["demo_outside_its_tenant"] else 0


if __name__ == "__main__":
    sys.exit(main())
