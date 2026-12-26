"""The ``openvisionsearch`` command.

    openvisionsearch demo                 # try it: example catalogue, opens /demo
    openvisionsearch serve                # run the API with your own settings
    openvisionsearch create-tenant NAME   # make a tenant with a key you supply

Every option can also be set the usual way, through environment variables or
a ``.env`` file (see docs/configuration.md). Options given here win. Settings
are read once, when the app is imported, so each command sets the environment
first and imports the app afterwards.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Optional

from openvisionsearch import __version__

DEMO_KEY = "ovs_demo_local_only_key"


def default_data_dir() -> Path:
    """Where state lives when nobody says: the platform's per-user data folder."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "openvisionsearch"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="openvisionsearch",
        description="Self-hosted visual product search.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    demo = commands.add_parser(
        "demo",
        help="run with the bundled example catalogue and open the demo page",
    )
    _server_options(demo, default_data_dir=default_data_dir() / "demo")
    demo.add_argument("--no-browser", action="store_true", help="don't open a browser")

    serve = commands.add_parser("serve", help="run the API server")
    _server_options(serve, default_data_dir=None)
    serve.add_argument(
        "--source-root",
        type=Path,
        help="folder that holds your catalogue folders (SOURCE_ROOT)",
    )

    tenant = commands.add_parser(
        "create-tenant",
        help="create a tenant in the local database, with an API key you supply",
        description="Create a tenant in the local database. Its API key comes from "
        "the TENANT_API_KEY environment variable, or a hidden prompt. The key is "
        "never printed, so it can't end up in logs or terminal history.",
    )
    tenant.add_argument("name", help='the shop\'s name, e.g. "My Shop"')
    tenant.add_argument("--data-dir", type=Path, help="APP_DATA_DIR of the server")

    arguments = parser.parse_args(argv)
    if arguments.command == "demo":
        return _demo(arguments)
    if arguments.command == "serve":
        return _serve(arguments)
    return _create_tenant(arguments)


def _server_options(parser: argparse.ArgumentParser, *, default_data_dir) -> None:
    parser.add_argument("--host", default="127.0.0.1", help="default: 127.0.0.1")
    parser.add_argument("--port", type=int, default=8000, help="default: 8000")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=default_data_dir,
        help="where the database lives (APP_DATA_DIR)"
        + (f"; default: {default_data_dir}" if default_data_dir else ""),
    )


def _demo(arguments: argparse.Namespace) -> int:
    from openvisionsearch.core.config import DEMO_ROOT

    arguments.data_dir = arguments.data_dir.expanduser().resolve()
    os.environ["APP_DATA_DIR"] = str(arguments.data_dir)
    os.environ["SOURCE_ROOT"] = str(DEMO_ROOT)
    # The built-in key is public, so it is safe to show. One the user set is not.
    shown_key = "the DEMO_API_KEY you set" if "DEMO_API_KEY" in os.environ else DEMO_KEY
    os.environ.setdefault("DEMO_API_KEY", DEMO_KEY)
    os.environ.setdefault("LOG_JSON", "false")
    url = f"http://{_browser_host(arguments.host)}:{arguments.port}/demo"
    print(
        f"OpenVisionSearch {__version__} demo\n"
        f"  page:     {url}\n"
        f"  API key:  {shown_key}\n"
        f"  data:     {arguments.data_dir}\n"
        "The first run downloads the model (about 600 MB) and indexes 37 example\n"
        "products; the page shows progress. Press Ctrl+C to stop.\n",
        flush=True,
    )
    if not arguments.no_browser:
        threading.Timer(2.0, webbrowser.open, args=(url,)).start()
    return _run(arguments.host, arguments.port)


def _serve(arguments: argparse.Namespace) -> int:
    if arguments.data_dir is not None:
        os.environ["APP_DATA_DIR"] = str(arguments.data_dir)
    if arguments.source_root is not None:
        os.environ["SOURCE_ROOT"] = str(arguments.source_root)
    return _run(arguments.host, arguments.port)


def _run(host: str, port: int) -> int:
    import uvicorn

    uvicorn.run("openvisionsearch.main:app", host=host, port=port)
    return 0


def _create_tenant(arguments: argparse.Namespace) -> int:
    if arguments.data_dir is not None:
        os.environ["APP_DATA_DIR"] = str(arguments.data_dir)

    supplied = os.environ.get("TENANT_API_KEY")
    if not supplied:
        if not sys.stdin.isatty():
            print("Set TENANT_API_KEY to the tenant's API key.", file=sys.stderr)
            return 2
        supplied = getpass.getpass("API key for this tenant (hidden): ")

    from openvisionsearch.core.errors import OpenVisionSearchError
    from openvisionsearch.dependencies import get_catalogue_service, get_database

    try:
        tenant, _ = get_catalogue_service().create_tenant(
            name=arguments.name, api_key=supplied
        )
    except OpenVisionSearchError as exc:
        print(exc.message, file=sys.stderr)
        return 1
    finally:
        get_database().close()
    print(f"Created tenant {tenant.id} ({tenant.name}). Use the API key you supplied.")
    return 0


def _browser_host(host: str) -> str:
    return "localhost" if host in ("0.0.0.0", "::", "127.0.0.1") else host


if __name__ == "__main__":
    raise SystemExit(main())
