"""Open or rescue an administrator's account directly in the database (no token, no API; needs DATABASE_URL).

    python scripts/staff.py create-admin asha "Asha V"
    python scripts/staff.py reset-password asha       # also unlocks and activates the account, ends its sessions
    python scripts/staff.py list

The temporary password is printed once. It must be changed at the first sign-in.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-admin")
    c.add_argument("username")
    c.add_argument("name", nargs="?", default="")
    sub.add_parser("reset-password").add_argument("username")
    sub.add_parser("list")
    a = ap.parse_args()

    from sqlalchemy import select

    from app.database.session import SessionLocal
    from app.models.entities import Staff
    from app.services import staff
    db = SessionLocal()
    try:
        if a.cmd == "list":
            for s in db.scalars(select(Staff).order_by(Staff.username)):
                print(f"{s.username:<24} {s.role:<11} {'active' if s.active else 'closed'}")
            return 0
        try:
            if a.cmd == "create-admin":
                s, password = staff.create(db, a.username, a.name, "admin")
            else:
                s = db.scalar(select(Staff).where(Staff.username == staff.clean_username(a.username)))
                if s is None:
                    raise staff.StaffError("Unknown account")
                password = staff.reset_password(db, s)
                s.active = True
        except staff.StaffError as exc:
            print(exc, file=sys.stderr)
            return 1
        staff.audit(db, a.cmd, actor=staff.SYSTEM, target=s.username, detail="scripts/staff.py")
        db.commit()
        print(f"{s.username} ({s.role}): temporary password {password}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
