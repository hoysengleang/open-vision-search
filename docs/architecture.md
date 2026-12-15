# Architecture

> **In transition.** The `/v1` product API (Milestone 1) is live and served by
> the native engine. The older image-level `/collections` routes still run on
> Qdrant until `/v1` covers them. See
> [the decision record](adr/0001-evolve-the-existing-repository.md).

## Product search (`/v1`)

```text
HTTP request ── X-API-Key ──▶ openvisionsearch/api/tenant_auth.py   key → tenant (never from the body)
  └─ openvisionsearch/api/routes/v1/*      thin handlers
      ├─ CatalogueService     tenants, sources, jobs, product lookup, image serving
      │    └─ JobRunner ──▶ CatalogueSyncService
      │                         ├─ ConnectorFactory → LocalManifestConnector
      │                         ├─ ImageLoader (every byte read goes through it)
      │                         ├─ EmbeddingProvider
      │                         └─ NativeSearchEngine + tenant-scoped repositories
      └─ ProductSearchService  embed query → engine → openvisionsearch/ranking grouping → search event
```

| Package | Responsibility |
| --- | --- |
| `openvisionsearch/connectors` | Read a merchant source into canonical `SourceProduct`s. No storage, no embedding |
| `openvisionsearch/ranking` | Group image hits into products. Future reranking lives here |
| `openvisionsearch/db/database.py` | The shared connection and its lock ([ADR 0008](adr/0008-shared-connection-and-in-process-jobs.md)) |
| `openvisionsearch/static/demo.html` | The `/demo` page. Plain HTML and JS, no build step |

Sync semantics (hashing, snapshots, deletes) are in
[catalogues.md](catalogues.md) and
[ADR 0009](adr/0009-snapshot-sync-and-image-serving.md).

## Foundation layers (Milestone 0)

| Package | Responsibility |
| --- | --- |
| `openvisionsearch/db` | SQLite connection setup, forward-only migrations, tenant-scoped repositories |
| `openvisionsearch/models` | Domain dataclasses: tenant, source, product, image, vector, job, analytics |
| `openvisionsearch/auth` | API key issuing and verification; resolves a request to one tenant |
| `openvisionsearch/search_engines` | The `SearchEngine` contract that the native engine and Qdrant both implement |
| `openvisionsearch/core/logging.py` | Structured JSON logs with credential redaction |

Tenant scope is bound when a repository is *constructed*, not passed per call,
so a query cannot be written without it. That is the mechanism behind the
specification's first priority; see
[ADR 0003](adr/0003-tenant-scope-in-repository-construction.md).

The native engine performs exact cosine search over vectors durably stored in
SQLite. Its in-memory cache is partitioned by `(tenant_id, model_version)` and
is rebuilt lazily after startup or a write. It supports strict category, stock,
price, brand, and nested product-attribute filters; unsupported filters fail
instead of being silently ignored.

## Request flow (legacy `/collections` API)

```text
HTTP request
  └─ openvisionsearch/api/routes/*        thin FastAPI handlers, no business logic
      └─ openvisionsearch/services/*      the actual work
          ├─ ImageLoader     path / URL / base64 → validated RGB image
          ├─ EmbeddingManager → EmbeddingProvider (OpenCLIP) → vector
          └─ VectorService   Qdrant reads and writes
```

## Layers

| Package | Responsibility |
| --- | --- |
| `openvisionsearch/api` | Routing, request/response shapes, form parsing. No business logic. |
| `openvisionsearch/core` | Settings, constants, error types, API key check. |
| `openvisionsearch/schemas` | Pydantic request and response models. |
| `openvisionsearch/services` | Business logic: loading, indexing, searching, collections. |
| `openvisionsearch/embedding` | Model abstraction: base contract, registry, manager, providers. |
| `openvisionsearch/providers` | External systems, currently Qdrant. |
| `openvisionsearch/utils` | Pure helpers for images, paths, and URLs. |
| `openvisionsearch/dependencies.py` | The one place services are constructed and wired. |

## Dependency wiring

Service classes never build their own collaborators; every dependency is passed in. All wiring lives in `openvisionsearch/dependencies.py`, which means:

- routes depend on one well-known place,
- tests construct services directly with fakes,
- there is no import-time work and no circular imports.

## Indexing pipeline

```text
for each requested image:
    load and validate it       ← one failure only fails that image
group loaded images into batches of EMBED_BATCH_SIZE:
    one forward pass through the model
    one Qdrant upsert per batch
```

Per-image loading keeps a single broken file from failing the whole request. Embedding and storage run in batches because the model forward pass dominates indexing time.

## Collection registry

Qdrant stores vectors; it does not track which embedding model produced them. Vectors from different models are not comparable, so the collection→model mapping is kept in a small JSON registry at `COLLECTION_METADATA_PATH` and consulted on every index and search call.

In Docker this file lives on the `app_state` named volume so it survives
restarts without giving the service write access to merchant images. If you run
several API replicas, put it on shared storage.

## Adding an embedding model

1. Implement `EmbeddingProvider` in `openvisionsearch/embedding/providers/`, providing `embed_image`; override `embed_images` for a real batched path.
2. If the model also encodes text into the *same* vector space, set `supports_text = True` and implement `embed_text` (and `embed_texts` for batching). That is all the text and hybrid search endpoints need. Leave it alone otherwise and those endpoints return a clear `TEXT_SEARCH_NOT_SUPPORTED`.
3. Register the class in `openvisionsearch/embedding/registry.py`.
4. Create collections with that provider name and the model's true `vector_size`.

Nothing else changes: the manager caches provider instances per (provider, model, pretrained, vector size).

## Errors

Every error is returned in one shape:

```json
{ "error": { "code": "IMAGE_TOO_LARGE", "message": "…", "details": {} } }
```

Services raise typed exceptions from `openvisionsearch/core/errors.py`; handlers registered in `register_exception_handlers` turn them into that response.
