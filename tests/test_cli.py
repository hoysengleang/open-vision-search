"""The `openvisionsearch` command line."""

import os
import sqlite3
import subprocess
import sys

import pytest

from openvisionsearch import __version__, cli
from openvisionsearch.auth import hash_api_key
from openvisionsearch.core.config import DEMO_ROOT


def run_cli(*arguments, env=None):
    return subprocess.run(
        [sys.executable, "-m", "openvisionsearch.cli", *arguments],
        capture_output=True,
        text=True,
        timeout=120,
        stdin=subprocess.DEVNULL,
        env={**os.environ, "LOG_JSON": "false", **(env or {})},
    )


def test_version() -> None:
    result = run_cli("--version")

    assert result.returncode == 0
    assert result.stdout.strip() == __version__


def test_create_tenant_stores_the_supplied_key_and_never_prints_it(tmp_path) -> None:
    key = "a-private-key-for-corner-shop"
    arguments = ("create-tenant", "Corner Shop", "--data-dir", str(tmp_path))

    result = run_cli(*arguments, env={"TENANT_API_KEY": key})
    again = run_cli(*arguments, env={"TENANT_API_KEY": key})

    assert result.returncode == 0, result.stderr
    assert "Corner Shop" in result.stdout
    assert again.returncode == 1
    assert "already in use" in again.stderr
    for output in (result.stdout, result.stderr, again.stdout, again.stderr):
        assert key not in output
    with sqlite3.connect(tmp_path / "app.db") as connection:
        stored = connection.execute(
            "SELECT k.key_hash, t.name FROM api_keys k JOIN tenants t ON t.id = k.tenant_id"
        ).fetchall()
    assert stored == [(hash_api_key(key), "Corner Shop")]
    assert key not in (tmp_path / "app.db").read_bytes().decode("latin-1")


@pytest.mark.parametrize(
    ("key", "code", "message"),
    [("", 2, "TENANT_API_KEY"), ("too-short", 1, "at least 16 characters")],
)
def test_create_tenant_needs_a_usable_key(tmp_path, key, code, message) -> None:
    result = run_cli(
        "create-tenant",
        "Corner Shop",
        "--data-dir",
        str(tmp_path),
        env={"TENANT_API_KEY": key},
    )

    assert result.returncode == code
    assert message in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("own_key", [None, "a-private-key-of-mine"])
def test_demo_prints_only_the_public_key(monkeypatch, capsys, tmp_path, own_key) -> None:
    environment = {k: v for k, v in os.environ.items() if k != "DEMO_API_KEY"}
    if own_key:
        environment["DEMO_API_KEY"] = own_key
    monkeypatch.setattr(os, "environ", environment)
    monkeypatch.setattr(cli, "_run", lambda host, port: 0)

    assert cli.main(["demo", "--no-browser", "--data-dir", str(tmp_path)]) == 0

    printed = capsys.readouterr().out
    assert (cli.DEMO_KEY in printed) is (own_key is None)
    assert "a-private-key-of-mine" not in printed
    assert os.environ["DEMO_API_KEY"] == (own_key or cli.DEMO_KEY)


def test_demo_points_the_server_at_the_bundled_catalogue(monkeypatch, tmp_path) -> None:
    # The CLI writes os.environ directly. A private copy keeps those writes from
    # leaking into later tests, where they would override explicit Settings.
    environment = {
        name: value
        for name, value in os.environ.items()
        if name not in ("APP_DATA_DIR", "SOURCE_ROOT", "DEMO_API_KEY", "LOG_JSON")
    }
    monkeypatch.setattr(os, "environ", environment)
    started = {}
    monkeypatch.setattr(
        cli, "_run", lambda host, port: started.update(host=host, port=port) or 0
    )

    assert (
        cli.main(["demo", "--no-browser", "--port", "8123", "--data-dir", str(tmp_path)])
        == 0
    )

    assert started == {"host": "127.0.0.1", "port": 8123}
    assert os.environ["SOURCE_ROOT"] == str(DEMO_ROOT)
    assert os.environ["APP_DATA_DIR"] == str(tmp_path.resolve())
    assert os.environ["DEMO_API_KEY"] == cli.DEMO_KEY


def test_the_bundled_catalogue_ships_with_the_package() -> None:
    manifest = DEMO_ROOT / "catalogue" / "catalogue.jsonl"

    assert manifest.is_file()
    assert len(manifest.read_text().splitlines()) == 37
    assert len(list((DEMO_ROOT / "catalogue" / "images").glob("*.jpg"))) == 38


@pytest.mark.parametrize("arguments", [[], ["unknown"]])
def test_bad_usage_exits_with_an_error(arguments) -> None:
    assert run_cli(*arguments).returncode == 2


def test_the_database_file_name_never_changes(tmp_path) -> None:
    """Existing installs keep their data in app.db; renaming it would orphan it."""
    from openvisionsearch.core.config import Settings

    assert Settings(APP_DATA_DIR=tmp_path).database_path == tmp_path / "app.db"
