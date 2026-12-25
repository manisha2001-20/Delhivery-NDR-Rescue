"""Give the console's TMS account a new API key and keep its records, STOP requests and erasures.

    TMS_API_KEY=<new key> DATABASE_URL=... SECRET_KEY=... python scripts/rotate_tms_key.py
    ... --other-account    the key belongs to another TMS account: start with an empty list of customers

Run it right before the server restarts with the new TMS_API_KEY. The key is read from the environment and never printed.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--other-account", action="store_true")
    a = ap.parse_args()

    from app.core.config import get_settings
    from app.database.session import SessionLocal
    from app.services import staff, tenants
    key = get_settings().tms_api_key
    if not key:
        print("TMS_API_KEY is not set", file=sys.stderr)
        return 1
    db = SessionLocal()
    try:
        if a.other_account:
            tenant = tenants.get_or_create_tenant(db, key, label="console", is_console=True)
        else:
            tenant = tenants.rotate_console_key(db, key)
        staff.audit(db, "new TMS key", actor=staff.SYSTEM, target=f"tenant {tenant.id}", detail="other account" if a.other_account else "same account")
        db.commit()
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    finally:
        db.close()
    print("Done. Now restart the server with this TMS_API_KEY.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
