# Changelog

Notable changes, newest first. Versions follow [Semantic Versioning](https://semver.org).

## Unreleased

### Added

- SQLite storage with tenant-scoped repositories.
- Native exact vector search engine (not yet wired to the API).
- Query-side region search: send a crop, or let the server detect objects. Off
  by default. See [ADR 0007](docs/adr/0007-query-side-region-search.md).
- ONNX Runtime embedding provider, so the server can run without PyTorch.
- CodeQL and Dependabot.

### Changed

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
