You are working on a free, open-source, self-hosted visual **product** search platform.

[`docs/VISUAL_PRODUCT_SEARCH_SPEC.md`](docs/VISUAL_PRODUCT_SEARCH_SPEC.md) is the source of truth. Developers connect a merchant catalogue, the platform indexes product images and metadata, and a shopper's photo returns visually similar **products**, not image rows.

Milestones 0 and 1 are built: the `/v1` product API runs on the native engine. The older `/collections` image routes still run on Qdrant until `/v1` covers them. The package is published to PyPI as `openvisionsearch`, with an `openvisionsearch` command line.

## Stack

- FastAPI for the API, SQLite plus NumPy for the native search engine (Qdrant only for the legacy API), OpenCLIP as the first embedding model, Pillow for decoding, httpx for downloads, Pydantic Settings for config, pytest for tests.

## Structure

```text
openvisionsearch/
  api/routes/     thin handlers; v1/ holds the product API
  connectors/     read merchant sources (local manifest today)
  core/           config, constants, errors, security
  db/             SQLite, migrations, tenant-scoped repositories
  ranking/        group image hits into products, title bonus
  schemas/        request and response models
  search_engines/ the SearchEngine contract and the native engine
  services/       business logic: sync, search, catalogue, bootstrap
  embedding/      base contract, registry, manager, providers/
  providers/      Qdrant (legacy API)
  static/         the /demo page
  utils/          image, path, url, id helpers
  cli.py          the `openvisionsearch` command
  dependencies.py the single composition root
```

`docs/architecture.md` explains the layering; `CONTRIBUTING.md` has the conventions.

## Rules

- **Tenant isolation is priority #1.** Scope belongs in storage, not only in handlers: tenant-scoped repositories take the tenant at construction. Never write an unscoped query or vector search.
- **The native engine is the default.** Qdrant is optional and must never be required for `docker compose up`.
- Record the embedding model version with every vector, and never compare vectors from different versions.
- No OpenCLIP or Qdrant logic in route files. Routes validate, call a service, return.
- Services take every collaborator as an explicit keyword argument. All wiring lives in `openvisionsearch/dependencies.py`; nothing constructs its own dependencies.
- Do not store original images. Vectors and metadata only.
- Store the embedding model per collection, and never mix vectors from different models in one collection.
- Every image source goes through `ImageLoader` so it inherits the size, format, path, and URL safety checks.
- Raise the typed errors in `openvisionsearch/core/errors.py`; every response shares one error shape.
- Keep endpoints language-independent and easy to call from any backend.
- Prefer a simple MVP over over-engineering.
- Record decisions and deviations as ADRs in `docs/adr/`.
- Measure ranking changes with `benchmarks/product_relevance.py` before changing a default.
- Credit for this project goes to its author, Leang (@hoysengleang). Do not add AI co-author lines or tool names to commits, PRs, or package metadata.
- Keep `python -m pytest`, `ruff check openvisionsearch tests examples benchmarks scripts`, and
  `ruff format --check openvisionsearch tests examples benchmarks scripts` green.
