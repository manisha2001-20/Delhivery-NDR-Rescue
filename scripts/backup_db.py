"""Back up the production database to this computer, then prove that the backup can be restored. Only reads from production.

    PROD_DATABASE_URL in .env (Render: the *external* URL; not as DATABASE_URL, or the local app would open production)
    python scripts/backup_db.py --pg-bin <folder with pg_dump> --check     # version, TLS and rights; no backup
    python scripts/backup_db.py --pg-bin <folder with pg_dump>             # backup, restore into a throwaway server, compare,
                                                                           # rehearse the migration on that copy
    python scripts/backup_db.py --pg-bin <...> --verify <file.dump.enc>    # prove an existing backup again, without production
    python scripts/backup_db.py --pg-bin <...> --restore <file.dump.enc>   # recovery, into the EMPTY database of RESTORE_DATABASE_URL
    python scripts/backup_db.py --decrypt <file.dump.enc> --to <file.dump> # the plain pg_dump file, for other tools

- The address and password are never printed, nor put on a command line, where other programs could read them.
- The session is read-only and encrypted, and the server must prove its name with a certificate of a public authority
  (PROD_DATABASE_CA=<file> for a private one). There is no switch to turn that off.
- Dump and comparison see the same moment (one exported snapshot).
- The file goes to ~/ndr-backups, encrypted with AES-256-GCM before it touches the disk, with a small .json beside it: time, checksum,
  rows and a content hash per table. The key is ~/.ndr-backup.key. WITHOUT THE KEY THE BACKUP IS LOST: keep a copy in a password manager.
- pg_dump must be at least as new as the server.
- Render's PostgreSQL gives every column an internal setting, pg_attver, that other servers refuse, so a plain pg_restore fails there.
  The restore here leaves out exactly that setting.
"""
import argparse
import hashlib
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import certifi
import psycopg
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from psycopg.conninfo import conninfo_to_dict

ROOT = Path(__file__).resolve().parents[1]
KEY = Path("~/.ndr-backup.key").expanduser()
MAGIC = b"NDR-BACKUP-1\n"
PG_ENV = {"host": "PGHOST", "port": "PGPORT", "user": "PGUSER", "password": "PGPASSWORD", "dbname": "PGDATABASE", "sslmode": "PGSSLMODE", "sslrootcert": "PGSSLROOTCERT"}


class Stop(Exception):
    pass


def source_url() -> str:
    url = os.environ.get("PROD_DATABASE_URL", "")
    env = ROOT / ".env"
    if not url and env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith("PROD_DATABASE_URL="):
                url = line.split("=", 1)[1].strip().strip("\"'")
    if not url:
        raise Stop("PROD_DATABASE_URL is not set (environment or .env)")
    return url


def parts(url: str) -> dict:
    """Connection settings: encrypted, and only to a server whose certificate is valid for its name, whatever the URL says."""
    try:
        d = conninfo_to_dict(url)
    except psycopg.Error:
        raise Stop("PROD_DATABASE_URL is not a PostgreSQL address") from None  # the original message quotes it
    if not all(d.get(k) for k in ("host", "user", "password", "dbname")):
        raise Stop("PROD_DATABASE_URL needs a host, user, password and database name")
    return {**{k: d[k] for k in ("host", "user", "password", "dbname")}, "port": str(d.get("port") or 5432), "sslmode": "verify-full",
            "sslrootcert": os.environ.get("PROD_DATABASE_CA") or certifi.where()}


def hide(text: str, d: dict) -> str:
    for k in ("password", "host", "user", "dbname"):
        text = text.replace(str(d[k]), f"<{k}>")
    return text


def target_dir(folder: Path) -> Path:
    folder = folder.expanduser().resolve()
    if folder == ROOT or ROOT in folder.parents or any((p / ".git").exists() for p in (folder, *folder.parents)):
        raise Stop("The backup must not be stored inside a Git repository")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def private(path: Path) -> None:
    if os.name == "nt":
        who = f"{os.environ.get('USERDOMAIN', '.')}\\{os.environ['USERNAME']}"
        subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{who}:F"], check=True, capture_output=True)
    else:
        path.chmod(0o600)


def key() -> bytes:
    if not KEY.exists():
        KEY.touch()
        private(KEY)
        KEY.write_text(secrets.token_hex(32))
        print(f"key               new: {KEY} (keep a copy in a password manager; without it the backups cannot be read)")
    try:
        k = bytes.fromhex(KEY.read_text().strip())
    except ValueError:
        k = b""
    if len(k) != 32:
        raise Stop(f"{KEY} is not a backup key")
    return k


def seal(data: bytes, k: bytes) -> bytes:
    nonce = secrets.token_bytes(12)
    return MAGIC + nonce + AESGCM(k).encrypt(nonce, data, MAGIC)


def unseal(data: bytes, k: bytes) -> bytes:
    n = len(MAGIC)
    try:
        if data[:n] != MAGIC:
            raise InvalidTag
        return AESGCM(k).decrypt(data[n:n + 12], data[n + 12:], MAGIC)
    except (InvalidTag, ValueError):
        raise Stop("The backup file is damaged, or was made with another key") from None


def run(tool: Path, args: list[str], d: dict, data: bytes | None = None, **extra: str) -> bytes:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")} | {PG_ENV[k]: str(d[k]) for k in PG_ENV if k in d} | extra
    r = subprocess.run([str(tool), *args], env=env, capture_output=True, input=data or b"")
    if r.returncode:
        raise Stop(f"{tool.stem} failed: {hide(r.stderr.decode(errors='replace').strip()[-600:], d)}")
    return r.stdout


def connect(d: dict, **kw) -> psycopg.Connection:
    try:
        return psycopg.connect(**d, connect_timeout=30, **kw)
    except psycopg.Error as exc:
        raise Stop(f"No connection: {hide(str(exc), d)[:400]}") from None


def fingerprint(c: psycopg.Connection, columns: dict[str, list[str]] | None = None) -> tuple[dict, dict]:
    """Rows and a hash of the content per table. `columns` limits it to what another copy had."""
    if columns is None:
        columns = {}
        for t, col in c.execute("SELECT table_name, column_name FROM information_schema.columns JOIN information_schema.tables USING (table_schema, table_name) "
                                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name, ordinal_position"):
            columns.setdefault(t, []).append(col)
    out = {}
    for setting in ("TimeZone = 'UTC'", "DateStyle = 'ISO, YMD'", "IntervalStyle = 'postgres'", "extra_float_digits = 1", "bytea_output = 'hex'"):
        c.execute(f"SET {setting}")  # the same moment must read the same on a server in another time zone
    for t, cols in columns.items():
        q = psycopg.sql.SQL("SELECT count(*), md5(coalesce(string_agg(h, '' ORDER BY h), '')) FROM (SELECT md5(x::text) h FROM (SELECT {} FROM {}) x) y").format(
            psycopg.sql.SQL(", ").join(map(psycopg.sql.Identifier, cols)), psycopg.sql.Identifier(t))
        out[t] = c.execute(q).fetchone()
    return out, columns


def report(c: psycopg.Connection) -> None:
    one = lambda q: c.execute(q).fetchone()  # noqa: E731
    ssl, ver, cipher = one("SELECT ssl, version, cipher FROM pg_stat_ssl WHERE pid = pg_backend_pid()")
    sup, crdb, crrole, byp = one("SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls FROM pg_roles WHERE rolname = current_user")
    print(f"server            PostgreSQL {one('SHOW server_version')[0]}")
    print(f"this connection   encrypted={ssl} {ver} {cipher}, read-only={one('SHOW transaction_read_only')[0]}")
    inside = c.execute("SELECT ssl, count(*) FROM pg_stat_ssl JOIN pg_stat_activity USING (pid) WHERE datname = current_database() AND usename = current_user "
                       "AND pid <> pg_backend_pid() GROUP BY 1").fetchall()
    print("other connections " + (", ".join(f"{n} encrypted={s}" for s, n in inside) or "none right now (the service may be asleep)"))
    print(f"this user         superuser={sup}, creates databases={crdb}, creates roles={crrole}, bypasses row security={byp}")
    owned, total = one("SELECT count(*) FILTER (WHERE tableowner = current_user), count(*) FROM pg_tables WHERE schemaname = 'public'")
    print(f"                  owns {owned} of {total} tables; separate ndr_app user: {one('SELECT count(*) FROM pg_roles WHERE rolname = $$ndr_app$$')[0] == 1}")
    writes = one("SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND (tableowner = current_user OR has_table_privilege(format('%I.%I', schemaname, tablename), 'INSERT, UPDATE, DELETE, TRUNCATE'))")[0]
    print(f"                  may change records in {writes} of {total} tables" + (": give backups their own user, see scripts/db_roles.sql" if writes else ""))
    print(f"size              {one('SELECT pg_size_pretty(pg_database_size(current_database()))')[0]}")
    print(f"migration         {one('SELECT version_num FROM alembic_version')[0]}")


class Throwaway:
    """An empty server on this computer with a random password; gone afterwards."""

    def __init__(self, pg: Path):
        self.pg, self.dir = pg, tempfile.TemporaryDirectory(prefix="ndr-restore-", ignore_cleanup_errors=True)

    def __enter__(self) -> dict:
        data, pw = Path(self.dir.name) / "data", secrets.token_hex(16)
        (f := Path(self.dir.name) / "pw").write_text(pw)
        subprocess.run([str(self.pg / "initdb"), "-D", str(data), "-U", "postgres", "-A", "scram-sha-256", f"--pwfile={f}", "-E", "UTF8", "--locale=C"],
                       check=True, capture_output=True)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.server = subprocess.Popen([str(self.pg / "postgres"), "-D", str(data), "-h", "127.0.0.1", "-p", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        d = {"host": "127.0.0.1", "port": str(port), "user": "postgres", "password": pw, "dbname": "postgres"}
        for _ in range(60):
            try:
                psycopg.connect(**d, connect_timeout=2).close()
                return d
            except psycopg.OperationalError:
                time.sleep(0.5)
        raise Stop("The throwaway server did not start")

    def __exit__(self, *_):
        subprocess.run([str(self.pg / "pg_ctl"), "-D", str(Path(self.dir.name) / "data"), "-m", "fast", "-w", "stop"], capture_output=True)
        self.server.wait(30)
        self.dir.cleanup()


def rehearse(copy: dict, before: dict, columns: dict) -> None:
    from sqlalchemy.engine import URL
    url = URL.create("postgresql+psycopg", copy["user"], copy["password"], copy["host"], int(copy["port"]), copy["dbname"]).render_as_string(hide_password=False)
    env = os.environ | {"DATABASE_URL": url, "RUN_MIGRATIONS": "true", "APP_ENV": "development"}
    r = subprocess.run([sys.executable, str(ROOT / "scripts/migrate.py")], env=env, capture_output=True, text=True, errors="replace")
    if r.returncode:
        raise Stop("The migration failed on the restored copy: " + hide(r.stderr.strip()[-600:], copy))
    with connect(copy) as c:
        after, _ = fingerprint(c, {t: cols for t, cols in columns.items() if t != "alembic_version"})
        if any(after[t] != before[t] for t in after):
            raise Stop("The migration changed existing rows: " + ", ".join(t for t in after if after[t] != before[t]))
        print(f"migration         rehearsed on the copy: now at {c.execute('SELECT version_num FROM alembic_version').fetchone()[0]}, every existing row unchanged")


def structure(c: psycopg.Connection) -> dict:
    """What a restore can lose without losing a row: keys, unique rules, indexes, and number generators that would hand out used ids."""
    kinds = dict(c.execute("SELECT contype::text, count(*)::int FROM pg_constraint WHERE connamespace = 'public'::regnamespace AND contype IN ('p', 'f', 'u') GROUP BY 1").fetchall())
    kinds["indexes"] = c.execute("SELECT count(*)::int FROM pg_indexes WHERE schemaname = 'public'").fetchone()[0]
    kinds["not valid"] = c.execute("SELECT count(*)::int FROM pg_constraint WHERE connamespace = 'public'::regnamespace AND NOT convalidated").fetchone()[0]
    return kinds


def used_ids(c: psycopg.Connection) -> list[str]:
    bad, sql = [], psycopg.sql
    for t, seq in c.execute("SELECT table_name, pg_get_serial_sequence(format('%I', table_name), 'id') FROM information_schema.columns "
                            "WHERE table_schema = 'public' AND column_name = 'id' AND data_type = 'integer'").fetchall():
        if seq and c.execute(sql.SQL("SELECT coalesce((SELECT max(id) FROM {}), 0) > (SELECT last_value FROM {})").format(
                sql.Identifier(t), sql.Identifier(*seq.split(".")))).fetchone()[0]:
            bad.append(t)
    return bad


_HOST_ONLY = re.compile(r"^ALTER TABLE ONLY \S+ ALTER COLUMN \S+ SET \(pg_attver=\d+\);\r?$\n?", re.M)


def portable(schema: str) -> tuple[str, int]:
    return _HOST_ONLY.subn("", schema)


def restore(pg: Path, dump: bytes, d: dict) -> None:
    """Tables first, from the cleaned-up text (it holds no rows), then rows, then keys and indexes, straight from the dump."""
    common = ["--exit-on-error", "--no-owner", "--no-acl"]
    schema, n = portable(run(pg / "pg_restore", [*common, "--section=pre-data", "-f", "-"], d, dump).decode("utf-8"))
    run(pg / "psql", ["-X", "-q", "-v", "ON_ERROR_STOP=1", "--single-transaction"], d, schema.encode("utf-8"), PGCLIENTENCODING="UTF8")
    for section in ("data", "post-data"):
        run(pg / "pg_restore", [*common, f"--section={section}", "-d", d["dbname"]], d, dump)
    if n:
        print(f"                  left out {n} settings that only the host's own PostgreSQL knows (pg_attver); no data")


def prove(pg: Path, file: Path, note: dict) -> None:
    """Read the file back from the disk, restore it into an empty server, compare, and rehearse the migration."""
    raw = file.read_bytes()
    if hashlib.sha256(raw).hexdigest() != note["sha256"]:
        raise Stop("The file does not have the recorded checksum")
    before = {t: tuple(v) for t, v in note["tables"].items()}
    with Throwaway(pg) as copy:
        restore(pg, unseal(raw, key()), copy)
        with connect(copy) as c:
            after, columns = fingerprint(c)
            shape, reused = structure(c), used_ids(c)
        if not before or after != before:
            raise Stop("The restored copy differs: " + ", ".join(t for t in before | after if before.get(t) != after.get(t)))
        if shape != note["structure"] or reused:
            raise Stop(f"The restored copy has other keys or indexes, or would reuse ids: {shape} {reused}")
        print(f"restore           identical: {len(before)} tables, {sum(n for n, _ in before.values()):,} rows; "
              f"{shape.get('p', 0)} primary, {shape.get('f', 0)} foreign, {shape.get('u', 0)} unique keys, {shape['indexes']} indexes; new ids continue after the old ones")
        for t, (n, _) in before.items():
            print(f"                  {t:<22}{n:>8,}")
        rehearse(copy, before, columns)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pg-bin", type=Path)
    ap.add_argument("--out", type=Path, default=Path("~/ndr-backups"))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--verify", type=Path)
    ap.add_argument("--restore", type=Path)
    ap.add_argument("--decrypt", type=Path)
    ap.add_argument("--to", type=Path)
    a = ap.parse_args()
    if a.decrypt:
        if not a.to or a.to.exists():
            raise Stop("--to must name a file that does not exist yet")
        plain = unseal(a.decrypt.read_bytes(), key())
        a.to = target_dir(a.to.parent) / a.to.name
        a.to.touch()
        private(a.to)
        a.to.write_bytes(plain)
        print(f"Written: {a.to}. It is NOT encrypted: delete it after the recovery.")
        return 0
    if not a.pg_bin and not a.check:
        raise Stop("--pg-bin is missing: the folder with pg_dump and pg_restore")
    if a.verify:
        prove(a.pg_bin, a.verify, json.loads(a.verify.with_suffix(".json").read_text()))
        return 0
    if a.restore:
        note = json.loads(a.restore.with_suffix(".json").read_text())
        target = parts(os.environ.get("RESTORE_DATABASE_URL", ""))
        with connect(target) as c:
            if c.execute("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'").fetchone()[0]:
                raise Stop("The target database is not empty: a backup is only restored into a new one")
        restore(a.pg_bin, unseal(a.restore.read_bytes(), key()), target)
        with connect(target) as c:
            if fingerprint(c)[0] != {t: tuple(v) for t, v in note["tables"].items()} or structure(c) != note["structure"]:
                raise Stop("The restored database differs from the backup: do not use it")
        print("Restored and identical to the backup. Next: scripts/db_roles.sql if used, repeat erasures, then change DATABASE_URL.")
        return 0
    d = parts(source_url())
    folder = None if a.check else target_dir(a.out)
    with connect(d, options="-c default_transaction_read_only=on") as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        report(c)
        if a.check:
            return 0
        k, made = key(), time.gmtime()
        snapshot = c.execute("SELECT pg_export_snapshot()").fetchone()[0]
        sealed = seal(run(a.pg_bin / "pg_dump", ["-Fc", "--no-owner", "--no-acl", f"--snapshot={snapshot}"], d, PGOPTIONS="-c default_transaction_read_only=on"), k)
        tables, _ = fingerprint(c)
        note = {"made_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", made), "sha256": hashlib.sha256(sealed).hexdigest(), "bytes": len(sealed),
                "server": c.execute("SHOW server_version").fetchone()[0], "structure": structure(c), "tables": tables}
    file = folder / time.strftime("ndr-%Y%m%dT%H%M%SZ.dump.enc", made)
    for path, content in ((file, sealed), (file.with_suffix(".json"), json.dumps(note, indent=1).encode())):
        path.touch()
        private(path)
        path.write_bytes(content)
    print(f"backup            {file} ({len(sealed):,} bytes, AES-256-GCM), made {note['made_utc']}\nsha256            {note['sha256']}")
    prove(a.pg_bin, file, note)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Stop as exc:
        print(f"STOPPED: {exc}", file=sys.stderr)
        sys.exit(1)
