# Changelog

Notable changes, newest first. Versions follow [Semantic Versioning](https://semver.org).

## Unreleased

### Fixed

- `GET /health` no longer creates a Qdrant client unless `?include_qdrant=true`
  asks for the check. It used to log a Qdrant version warning on installs that
  do not run Qdrant.

## 0.2.1

### Fixed

- The Docker image starts with a plain `docker run`. It used to stop with
  `Permission denied: 'data'` unless `APP_DATA_DIR` was set, as Compose does.
  CI now starts the image to catch this.

## 0.2.0

### Added

- **Published on PyPI** as `openvisionsearch`, with a command line:
  `openvisionsearch demo`, `serve`, and `create-tenant`. The example catalogue
  ships inside the package. The Docker image installs the same package, and
  tagged releases publish both (`.github/workflows/release.yml`).

- **`/v1` product search.** Connect a catalogue, sync it, and search by photo or
  by product. Results are products, each with its best-matching image. Every
  call is scoped to the tenant that owns the API key.
- Local manifest connector: a JSON Lines file plus a folder of images (or image
  URLs). See [docs/catalogues.md](docs/catalogues.md).
- Incremental sync jobs with content hashing, deletes, and a per-record error
  report. A damaged manifest can never delete live products.
- Strict filters on category, brand, stock, and price; "similar products";
  click and relevance feedback; `GET /ready`.
- An example catalogue of 37 products with CC0 photos from Wikimedia Commons,
  indexed automatically on first start with `DEMO_API_KEY`.
- A demo page at `/demo`.
- `ADMIN_API_KEY` for creating tenants.
- API keys are stored with a slow password hash (PBKDF2), and `create-tenant`
  takes the key from you instead of printing one. See
  [ADR 0012](docs/adr/0012-slow-hash-for-api-keys.md).
- A title bonus on `/v1` (`TEXT_MATCH_WEIGHT`, default 0.5): CLIP's match
  between the photo and "a photo of <title>" reorders the visual shortlist.
  Results now carry `visual_score` next to `score`.
- `benchmarks/product_relevance.py` and 28 labelled CC0 query photos, so
  ranking changes are measured on real photos.
- `benchmarks/native_engine.py` for search speed at catalogue scale.
- Sources indexed with an older model version are re-synced automatically at
  startup.

- SQLite storage with tenant-scoped repositories.
- Native exact vector search engine, which serves `/v1`.
- Query-side region search: send a crop, or let the server detect objects. Off
  by default. See [ADR 0007](docs/adr/0007-query-side-region-search.md).
- ONNX Runtime embedding provider, so the server can run without PyTorch.
- CodeQL and Dependabot.

### Changed

- **The Python package is now `openvisionsearch`**, not `app`, so it can be
  installed without clashing with other projects. Imports change from
  `app.…` to `openvisionsearch.…`; the uvicorn target is
  `openvisionsearch.main:app`. The database file is still `app.db`.
- Runtime dependencies are declared once, in `pyproject.toml`.

- **`SEARCH_ENGINE` now defaults to `native`**, and `docker compose up` no
  longer starts Qdrant. The legacy `/collections` API still uses Qdrant; start
  it with `docker compose --profile qdrant up`.
- Compose publishes the API on `127.0.0.1` only. Set `APP_BIND_ADDRESS` to
  change that.
- `API_KEY` now protects only the legacy API; `/v1` uses tenant keys.
- The `UNKNOWN_SEARCH_ENGINE` error is replaced by `SEARCH_ENGINE_NOT_AVAILABLE`.
- **`IMAGE_FRAMING` now defaults to `crop`.** On real photos it put the right
  kind of product first 82% of the time against 68% for `pad`. Existing legacy
  collections keep the framing they were built with.
- The native engine filters in SQL and picks the top results with NumPy instead
  of checking every product in Python: at 20,000 products a search went from
  282 ms to 2 ms, and the first search after a restart from 2.9 s to 0.2 s.

- `/docs` uses Scalar instead of Swagger UI. ReDoc is still at `/redoc`.
- README shortened; settings moved to `docs/configuration.md` and search
  features to `docs/searching.md`.
- The container runs as a non-root user with a read-only filesystem.
- Qdrant is pinned to a fixed release and no longer published on the host.
- The container and CI install CPU-only PyTorch.
- Compose keeps the collection registry in the `app_state` volume. Existing
  deployments need to move `./data/collections.json`; see
  [deployment](docs/deployment.md#moving-an-existing-registry).

### Fixed

- Unsupported filter values return `UNSUPPORTED_FILTER` instead of a 500.
- Stricter image loading, URL validation, and API key handling.
