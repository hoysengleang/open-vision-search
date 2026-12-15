# Roadmap

Milestones follow [the specification](VISUAL_PRODUCT_SEARCH_SPEC.md).

## Done

**Image search API (`/collections`)**

- Collections with the embedding model fixed per collection
- Indexing by URL, upload, local path, folder, and base64
- Image, text, hybrid, and batch search
- Metadata filters (exact, any-of, numeric range) and paginated record listing
- Pad framing and optional multi-view embedding
- Query-side crops and optional object detection
- ONNX Runtime provider, so search runs without PyTorch
- Path, URL, and image safety checks, including per-redirect validation
- Optional API key and CORS
- Docker Compose with persistent volumes; Scalar docs at `/docs`

**Milestone 0: foundation**

- SQLite schema and a forward-only migration runner
- Tenant-scoped repositories that refuse cross-tenant writes
- API keys stored as hashes, each resolving to one tenant
- The `SearchEngine` contract, with tenant and model version required on every query
- Native exact-search engine backed by SQLite
- Structured JSON logging with credential redaction

**Milestone 1: end-to-end native search**

- Local manifest connector (JSON Lines plus a mounted image folder)
- Catalogue sync with content hashes, deletes, and per-record job reports
- `/v1` product API: tenants, sources, jobs, products, image and similar-product search, feedback
- Product grouping, so results are products rather than image rows
- The native engine serves `/v1`; `docker compose up` needs no Qdrant
- A bundled example catalogue of 37 products with CC0 photos, synced on first start
- A demo page at `/demo`
- A relevance set of 28 real photos (`benchmarks/product_relevance.py`) and the
  title bonus it justified
- Exact search at 100,000 products in under 10 ms (`benchmarks/native_engine.py`)

## Next

- A larger relevance set, with Recall@K and MRR checked in CI
- Text and hybrid search on `/v1`
- More reranking signals (category, attributes) next to the title bonus
- Retire `/collections` once `/v1` covers it
- A JavaScript client and embeddable widget
- `PATCH` to update metadata without re-embedding
- Negation and nested metadata filters
- Qdrant payload indexes for fast filtered search on large collections
- Duplicate detection with perceptual hashes
- Go and Ruby examples

## Later

- Background indexing jobs with progress
- Direct S3/R2/MinIO connectors
- Prometheus metrics and rate limiting
- GPU image and published benchmarks
- More embedding models (SigLIP, DINOv2, MobileCLIP)
- A frozen v1.0 API and client SDKs

## Known limits

- **One vector per catalogue image.** Query photos can be cropped, but a
  cluttered catalogue photo is still embedded whole. Product grouping now
  exists, so cropped catalogue regions can be added as extra vectors of the
  same product. See [ADR 0007](adr/0007-query-side-region-search.md).
- **One API process per database.** Sync runs on a background thread inside it.
  See [ADR 0008](adr/0008-shared-connection-and-in-process-jobs.md).
- **Every sync re-reads every image** to hash it. See
  [ADR 0009](adr/0009-snapshot-sync-and-image-serving.md).
- **Exact search only.** Measured to 100,000 products; beyond that, measure
  before adding an approximate index.
- **One API key per server** on the legacy `/collections` API.

## Not planned

- Hosting original images
- Mixing models in one collection
- A shopper-facing UI
