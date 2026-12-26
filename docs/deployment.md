# Deployment

## pip

```bash
pip install openvisionsearch
openvisionsearch serve --host 0.0.0.0 --port 8000 \
  --data-dir /var/lib/openvisionsearch --source-root /srv/catalogues
```

`serve` reads every other setting from the environment or a `.env` file in the
working directory, exactly like the container (see
[configuration](configuration.md)). Run it under systemd or another supervisor,
behind a reverse proxy that terminates TLS. One process per data directory
([ADR 0008](adr/0008-shared-connection-and-in-process-jobs.md)). Create tenants
on the same machine with `openvisionsearch create-tenant "Shop name" --data-dir
/var/lib/openvisionsearch`. It asks for the tenant's API key, or reads it from
`TENANT_API_KEY`; make one with `openssl rand -hex 32`.

On Linux servers without an NVIDIA GPU, install the CPU build of PyTorch first
(`pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu`).
Otherwise pip pulls the CUDA build, which is several gigabytes.

## Docker Compose (recommended)

```bash
cp .env.example .env     # optional, defaults work
docker compose up --build -d
curl http://localhost:8000/health
```

The compose file gives you:

- one container: the API with the native search engine, published on
  `127.0.0.1:8000`. Set `APP_BIND_ADDRESS=0.0.0.0` to expose it, but unset
  `DEMO_API_KEY` first, because that key is public,
- `./openvisionsearch/demo/catalogue` mounted read-only at `/sources/catalogue`, which is the
  demo tenant's catalogue. Mount your own catalogues next to it under `/sources`,
- an `app_state` volume for SQLite (products, vectors, jobs, keys) and the
  legacy collection registry,
- a `model_cache` volume so model weights are downloaded once, not on every rebuild,
- `./data/images` mounted read-only for the legacy `/collections` API.

Point health checks at `/ready`; it fails while the database or engine is
unavailable. Back up the `app_state` volume to back up everything `/v1` knows;
catalogue images stay wherever you mount them from.

Qdrant only serves the legacy `/collections` API. Start it with
`docker compose --profile qdrant up`; it then gets a `qdrant_storage` volume.

The API process runs as the unprivileged `openvisionsearch` user (UID 10001),
with a read-only root filesystem, all Linux capabilities dropped, and a small
temporary filesystem for uploaded request bodies. Qdrant is pinned to a specific
release so an ordinary rebuild cannot silently change the database version.

Qdrant's ports are intentionally not published on the host. If an operator
needs direct local access for maintenance, use a Compose override that publishes
port 6333 temporarily, then remove the override when finished.

### Moving an existing registry

Older Compose configurations stored the collection registry at
`./data/collections.json`. Before removing an old deployment, preserve that file.
After backing it up, initialize the new container and copy the registry into the
named volume before startup:

```bash
docker compose create api
docker compose cp ./data/collections.json api:/data/state/collections.json
docker compose up -d
```

Verify `GET /collections` before retiring the old copy. The `app_state` volume
then retains the existing collection-to-model mappings across container updates.

## First-request latency

The OpenCLIP weights (~600 MB for `ViT-B-32`) download on first use and take a few seconds to load. `WARMUP_MODEL_ON_STARTUP=true` (the compose default) moves that cost into container startup so the first real search is fast. Expect the very first `docker compose up` to spend a minute fetching weights.

## Sizing

| Load | Guidance |
| --- | --- |
| Indexing throughput | Raise `EMBED_BATCH_SIZE` (32–64 on a GPU). |
| Indexing memory | Images stream through the pipeline one batch at a time, so peak memory is `EMBED_BATCH_SIZE` x decoded image size, not catalogue size. A batch of 16 at ~2 MB each is ~32 MB, whether you index 100 images or 100,000. |
| CPU-only | Works fine for catalogues in the tens of thousands. Budget roughly 50–150 ms per image per core. |
| GPU | Install a CUDA build of torch in the image; the provider selects CUDA automatically when available. |
| Many collections | Each distinct model loads its own weights into memory. Prefer one model unless you truly need more. |

Vector storage is roughly `vector_size × 4 bytes` per image plus payload, about 2 KB per image for `ViT-B-32`.

## Running without PyTorch

The default `openclip` provider needs PyTorch, which makes up most of the image
size. For small deployments, export the model once and serve it with ONNX
Runtime instead. The vectors are the same.

The saving is in the libraries, not the weights: the exported model is about
the same size as the checkpoint. On one test machine `torch` plus `torchvision`
took about 346 MB, against about 68 MB for `onnxruntime` plus `tokenizers`.
Linux container wheels differ, so measure on your own platform.

Export on any machine that can install the full requirements:

```bash
PYTHONPATH=. python scripts/export_onnx.py --output-dir data/models
```

This writes an image encoder, a text encoder, and a tokenizer. It then loads
them through the ONNX provider and compares the output with PyTorch, and fails
if they differ.

Copy the files to the server, install the smaller runtime, and configure the
service:

```bash
pip install -r requirements-onnx.txt
```

```bash
DEFAULT_EMBEDDING_PROVIDER=onnx
ONNX_IMAGE_MODEL_PATH=data/models/image_encoder.onnx
ONNX_TEXT_MODEL_PATH=data/models/text_encoder.onnx
ONNX_TOKENIZER_PATH=data/models/tokenizer.json
```

Leave `ONNX_TEXT_MODEL_PATH` unset if you only search by image. `/models` then
reports `supports_text: false` and text and hybrid search are refused.

Framing, multi-view averaging, and batching work the same as with `openclip`.
The preprocessing is a reimplementation of the same transform, and a test
checks that the output matches.

To enable the query-side object detector, export it the same way. It uses the
same ONNX runtime:

```bash
PYTHONPATH=. python scripts/export_detector_onnx.py --output-dir data/models
```

```bash
DETECTOR_PROVIDER=owlvit
DETECTOR_MODEL_PATH=data/models/detector.onnx
DETECTOR_TOKENIZER_PATH=data/models/detector_tokenizer.json
```

The detector export is also checked against the reference processor and
PyTorch before it finishes.

## Running behind your own API

Keep OpenVisionSearch on a private network and call it from your backend. If you must expose it:

1. set `API_KEY` and send `X-API-Key`,
2. narrow `CORS_ALLOW_ORIGINS` to your real origins,
3. leave `ALLOW_PRIVATE_URLS=false` so callers cannot use the service to reach your internal network,
4. terminate TLS at your reverse proxy,
5. set `API_PREFIX` if you mount it under a path such as `/visual-search`.

## Multiple API replicas

Vectors are already shared, since every replica talks to the same Qdrant. The collection registry is a file, so replicas must share it: put `COLLECTION_METADATA_PATH` on a shared volume, or run a single API replica and scale later.

## Backups

- **Qdrant:** snapshot the `qdrant_storage` volume, or use Qdrant's own snapshot API.
- **Registry:** back up the `app_state` volume containing the JSON file at
  `COLLECTION_METADATA_PATH`. It is small and it is the only record of which
  model each collection uses.

Losing the registry does not lose your vectors, but nothing will know how to query them until it is restored.

## Upgrading the model

You cannot change a collection's model in place, because existing vectors cannot be compared with new queries. Instead:

1. create a new collection with the new model,
2. re-index into it,
3. switch your application over,
4. delete the old collection.
