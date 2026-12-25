"""Bring the schema up to date as the owner of the database, for a server that runs with RUN_MIGRATIONS=false.

    DATABASE_URL=<owner's URL> python scripts/migrate.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ["RUN_MIGRATIONS"] = "true"

from app.database.session import init_db  # noqa: E402

init_db()
print("The database is at the latest migration.")
