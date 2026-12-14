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

## In progress: Milestone 1, end-to-end native search

- Local manifest connector (JSON Lines plus a mounted image folder)
- Catalogue sync with content hashes, deletes, and job progress
- `/v1` product API, replacing `/collections`
- Product grouping, so results are products rather than image rows
- Wiring the native engine into the API
- An example catalogue that runs with no external account

## Next

- A demo page: drop in an image, see results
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
  cluttered catalogue photo is still embedded whole. Fixing that needs product
  grouping first. See [ADR 0007](adr/0007-query-side-region-search.md).
- **Indexing is synchronous.** Large backfills are many HTTP calls, not a job.
- **One API key per server** on the current `/collections` API.

## Not planned

- Hosting original images
- Mixing models in one collection
- A shopper-facing UI
