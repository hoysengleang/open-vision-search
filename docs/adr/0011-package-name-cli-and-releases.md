# 0011: Ship as the `openvisionsearch` package, with a CLI and tagged releases

**Status:** Accepted · 2026-12-15 · Deviates from the Section 19 layout

## Context

The code lived in a top-level package called `app`, which Section 19 also
suggests. That's fine inside a container. But installed from PyPI, a package
named `app` lands in site-packages next to every other project's `app` and
breaks one of them. Docker also asks people to clone the repository and build
an image just to try the project.

## Decision

- The import package is `openvisionsearch`, the same as the distribution name.
- `pyproject.toml` is the only place runtime dependencies are declared.
  `requirements*.txt` install the package from it.
- The package ships the `/demo` page, the SQL migrations, and the 37-product
  example catalogue (about 2 MB), so `pip install openvisionsearch &&
  openvisionsearch demo` works offline after the model download.
- `openvisionsearch serve | demo | create-tenant` is a small argparse wrapper
  that sets environment variables and starts uvicorn. Every option is still a
  normal setting, so pip and Docker installs are configured the same way.
  `create-tenant` writes to the local database, so a single-machine install
  doesn't need `ADMIN_API_KEY`.
- The Docker image installs the package and runs `openvisionsearch serve`.
- A `v*` tag publishes to PyPI with Trusted Publishing (no stored token) and to
  GHCR for amd64 and arm64. The job refuses a tag that doesn't match
  `__version__`.

## Consequences

- Imports and the uvicorn target change. The SQLite file name stays `app.db`,
  and a test pins it so upgrades keep their data.
- The default `SOURCE_ROOT` is the bundled demo folder. Production installs
  set it to their own catalogue folder, as before.
