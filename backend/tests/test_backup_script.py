"""scripts/backup_db.py: what it must refuse, and that it never shows the address. A real dump and restore needs the PostgreSQL
programs and is described in docs/SECURITY.md."""
import importlib.util
import subprocess

import pytest

from app.database.session import BACKEND_DIR

spec = importlib.util.spec_from_file_location("backup_db", BACKEND_DIR.parent / "scripts" / "backup_db.py")
b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)
URL = "postgresql://owner_1:pa55-word-xyz@db.example.net/shop"


@pytest.mark.parametrize("given", ["", "?sslmode=disable", "?sslmode=require", "?sslmode=verify-full&sslrootcert=other.pem"])
def test_the_server_must_always_prove_its_name(given):
    d = b.parts(URL + given)
    assert d["sslmode"] == "verify-full" and d["sslrootcert"] == b.certifi.where()


def test_a_backup_is_unreadable_without_its_key_and_a_changed_one_is_refused():
    k = b.secrets.token_bytes(32)
    sealed = b.seal(b"Testname Example 000 Sample Street", k)
    assert b"Testname" not in sealed and b.unseal(sealed, k) == b"Testname Example 000 Sample Street"
    for data, key in ((sealed, b.secrets.token_bytes(32)), (sealed[:-1] + bytes([sealed[-1] ^ 1]), k), (sealed[:40], k), (b"", k)):
        with pytest.raises(b.Stop):
            b.unseal(data, key)


@pytest.mark.parametrize("bad", ["nonsense pa55-word-xyz", "postgresql://db.example.net/shop"])
def test_a_wrong_address_is_refused_without_quoting_it(bad):
    with pytest.raises(b.Stop) as e:
        b.parts(bad)
    assert "pa55" not in str(e.value) and "example" not in str(e.value)


def test_no_backup_inside_the_repository(tmp_path):
    for folder in (b.ROOT, b.ROOT / "data" / "x"):
        with pytest.raises(b.Stop):
            b.target_dir(folder)
        assert not (b.ROOT / "data" / "x").exists()


def test_the_password_is_not_on_the_command_line_nor_in_an_error(monkeypatch):
    seen = {}

    def fake(cmd, env, **kw):
        seen.update(cmd=cmd, env=env)
        return subprocess.CompletedProcess(cmd, 1, b"", b'connection to "db.example.net" as owner_1 with pa55-word-xyz failed')
    monkeypatch.setattr(b.subprocess, "run", fake)
    d = b.parts(URL)
    with pytest.raises(b.Stop) as e:
        b.run(b.Path("pg_dump"), ["-Fc"], d)
    assert "pa55-word-xyz" not in " ".join(seen["cmd"]) and seen["env"]["PGPASSWORD"] == "pa55-word-xyz" and seen["env"]["PGSSLMODE"] == "verify-full"
    assert not [x for x in ("pa55", "db.example.net", "owner_1") if x in str(e.value)]


def test_a_restore_leaves_out_the_setting_of_the_host_and_nothing_else():
    keep = ("CREATE TABLE public.a (id integer NOT NULL);\nALTER TABLE ONLY public.a ALTER COLUMN id SET DEFAULT nextval('public.a_id_seq'::regclass);\n"
            "ALTER TABLE ONLY public.a ALTER COLUMN id SET (n_distinct=5);\n")
    for end in ("\n", "\r\n"):
        got, n = b.portable(keep + f"ALTER TABLE ONLY public.a ALTER COLUMN id SET (pg_attver=27129080);{end}ALTER TABLE ONLY public.a ALTER COLUMN b SET (pg_attver=1);{end}" + keep)
        assert (got, n) == (keep + keep, 2)
