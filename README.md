# OpenVisionSearch

[![CI](https://github.com/hoysengleang/open-vision-search/actions/workflows/ci.yml/badge.svg)](https://github.com/hoysengleang/open-vision-search/actions/workflows/ci.yml)
[![CodeQL](https://github.com/hoysengleang/open-vision-search/actions/workflows/codeql.yml/badge.svg)](https://github.com/hoysengleang/open-vision-search/actions/workflows/codeql.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PyPI](https://img.shields.io/pypi/v/openvisionsearch.svg)](https://pypi.org/project/openvisionsearch/)
[![Python 3.9–3.12](https://img.shields.io/badge/python-3.9%E2%80%933.12-blue.svg)](pyproject.toml)

Search your own product catalogue with a photo.

You point it at a catalogue (a JSON Lines file and a folder of images), it
indexes every product image with a CLIP model, and a shopper's photo comes back
as a list of your products: each one once, with the image that matched and a
link to its page in your shop. It runs on your own machine or server, with no
external service and no account.

![The demo page: connect, drop in a teapot photo, get teapots back, click Similar, filter to in-stock shoes](https://raw.githubusercontent.com/hoysengleang/open-vision-search/main/docs/images/demo.gif)

*Recorded live against the bundled example catalogue. None of the query
photos are in it. [Watch the 50-second walkthrough](https://github.com/hoysengleang/open-vision-search/blob/main/docs/media/openvisionsearch-demo.webm)
(install, demo page, API call).*

## Try it

With Python 3.9 or newer:

```bash
pip install openvisionsearch
openvisionsearch demo
```

Your browser opens <http://localhost:8000/demo>. Connect with the key
`ovs_demo_local_only_key` (the terminal prints it too).

On Linux without an NVIDIA GPU, install the CPU build of PyTorch first. It is
about 200 MB instead of several GB:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
```

Or with Docker, no Python needed:

```bash
git clone https://github.com/hoysengleang/open-vision-search.git
cd open-vision-search
docker compose up --build
```

Either way, the first start downloads the model weights (about 600 MB, once)
and indexes the bundled example catalogue: 37 products and 38 public-domain
photos. That takes about 6 seconds on a laptop CPU once the model is there,
and the demo page shows progress. Drop in any photo, or drag one of the
catalogue cards into the drop zone.

The demo key is printed in this README, so it is for trying things out on your
own machine. Both ways listen on `127.0.0.1` only, and the server refuses the
key when `APP_ENV=production`.

## How it works

```text
catalogue.jsonl + images ──sync──▶ CLIP image vectors ──▶ SQLite
                                                            │
shopper photo ──▶ CLIP vector ──▶ cosine search (exact) ───┘
                                        │
                         group image hits by product, apply filters
                                        │
                     products, best-matching image, your product link
```

- **Products, not images.** A product with five photos is one result, scored
  by its best-matching photo.
- **Sync is incremental.** Each image is hashed when it's read. Unchanged
  products are skipped, edited ones are re-embedded, and products removed from
  the file disappear from search. If a line in the file is broken, nothing is
  deleted on that run: a typo should never take a live product offline.
- **Tenants are isolated in storage.** Every key belongs to one tenant, and
  every query is scoped to that tenant below the API layer. Another tenant's
  product id gets the same 404 as an id that doesn't exist.
- **Nothing extra to run.** Vectors live in SQLite next to the product data and
  are searched exactly in memory with NumPy. Qdrant is optional and only used by
  the legacy API.
- **No stored photos.** Shoppers' photos are embedded and discarded.
  Catalogue images stay where you keep them and are read when needed.

## Use your own catalogue

One product per line. `images` are paths relative to the folder, or `https`
URLs:

```json
{"id": "SHOE-123", "title": "Black Running Shoe", "category": "shoes", "brand": "Stride", "price": 79.99, "currency": "USD", "in_stock": true, "attributes": {"color": "black"}, "images": ["images/shoe-123-front.jpg", "images/shoe-123-side.jpg"], "source_url": "https://shop.example/products/shoe-123"}
```

Put the folder inside a folder of catalogues, say `./catalogues/my-shop/`, and
start the server pointing at it:

```bash
openvisionsearch serve --source-root ./catalogues --data-dir ./ovs-data

# In another terminal: make an API key, save it somewhere safe, and create a tenant.
export SHOP_KEY=$(openssl rand -hex 32)
TENANT_API_KEY=$SHOP_KEY openvisionsearch create-tenant "My Shop" --data-dir ./ovs-data
```

With Docker, mount the folder instead (`- ./my-shop:/sources/my-shop:ro` under
`volumes` in `docker-compose.yml`), set `ADMIN_API_KEY` in `.env`, and create
the tenant over HTTP with `POST /v1/tenants`. Then:

```bash
# 1. Register the folder and start a sync.
curl -s -X POST localhost:8000/v1/sources \
  -H "X-API-Key: $SHOP_KEY" -H 'Content-Type: application/json' \
  -d '{"name": "Main catalogue", "config": {"path": "my-shop"}}'
curl -s -X POST localhost:8000/v1/sources/$SOURCE_ID/sync -H "X-API-Key: $SHOP_KEY"

# 2. Watch it. The finished job lists every product or image that failed, and why.
curl -s localhost:8000/v1/jobs/$JOB_ID -H "X-API-Key: $SHOP_KEY"

# 3. Search.
curl -s -X POST localhost:8000/v1/search/image -H "X-API-Key: $SHOP_KEY" \
  -F image=@photo.jpg -F limit=10 -F in_stock=true -F max_price=100
```

Each result looks like this:

```json
{
  "product": {"id": "prod_3fa…", "external_id": "SHOE-123", "title": "Black Running Shoe",
              "price": 79.99, "currency": "USD", "in_stock": true,
              "source_url": "https://shop.example/products/shoe-123"},
  "matched_image": {"id": "img_…", "url": "/v1/products/prod_3fa…/images/img_…"},
  "score": 1.004,
  "visual_score": 0.873
}
```

`visual_score` is the cosine similarity of the best-matching photo, between -1
and 1. `score` adds a small bonus when the photo also matches the product's
title (CLIP compares images and text in one space); results are ordered by it.
Neither is a percentage. The full catalogue format,
including what happens on each kind of change, is in
[docs/catalogues.md](https://github.com/hoysengleang/open-vision-search/blob/main/docs/catalogues.md).

## What to expect

The default model is general-purpose CLIP (`ViT-B-32`). It is good at "same
kind of thing, similar look": shoes find shoes, a blue-and-white teapot finds
blue-and-white ceramics. It is not built to recognise an exact SKU.

We measure quality with 28 real photos of products that are *not* in the
example catalogue, scored on whether the right kind of product comes back
(`benchmarks/product_relevance.py`):

| | right type first | right type in top 4 | MRR |
| --- | --- | --- | --- |
| previous defaults | 68% | 75% | 0.73 |
| current defaults (centre crop + title bonus) | 89% | 100% | 0.93 |

That's a small set and an easy catalogue, so treat it as a regression check,
not a promise. Busy photos where the product is small are still the weak spot.
Send a crop (`crop_x`, `crop_y`, `crop_width`, `crop_height`, as fractions of
the image) when the shopper can point at the product, and run the benchmark
against your own photos before you trust it.

Speed on a laptop CPU (`benchmarks/native_engine.py`, 512-dim
vectors, random data):

| catalogue | search, no filter | search, 2 filters | first search after restart |
| --- | --- | --- | --- |
| 20,000 products / 40,000 images | 2 ms | 8 ms | 0.2 s |
| 100,000 products / 200,000 images | 9 ms | 43 ms | 1.0 s |

Embedding the shopper's photo adds about 50 ms on CPU. Search is exact (no
approximate index), so the same query always gives the same answer.

## Endpoints

`/v1` is the product API. Every `/v1` call needs a tenant key in `X-API-Key`.

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Liveness; `?include_qdrant=true` also checks Qdrant |
| `GET` | `/ready` | Database and search engine can serve `/v1` |
| `POST` | `/v1/tenants` | Create a tenant and its API key (admin key only) |
| `POST` | `/v1/sources` | Register a catalogue folder |
| `GET` | `/v1/sources` | List sources with their latest sync |
| `GET` | `/v1/sources/{source_id}` | One source and its latest sync |
| `POST` | `/v1/sources/{source_id}/sync` | Start a sync; returns a job |
| `GET` | `/v1/jobs/{job_id}` | Sync progress and per-record errors |
| `GET` | `/v1/products` | Browse indexed products |
| `GET` | `/v1/products/{product_id}` | One product and its images |
| `GET` | `/v1/products/{product_id}/images/{image_id}` | An image, read from its source |
| `POST` | `/v1/search/image` | Find products that look like a photo |
| `POST` | `/v1/search/products/{product_id}/similar` | More like this product |
| `POST` | `/v1/search/{search_id}/feedback` | Record a click or a relevance judgement |

The older image API (`/collections`, one result per image, needs Qdrant via
`docker compose --profile qdrant up`) still works and will be retired once `/v1`
covers what it does:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/models` | Embedding models this server can use |
| `POST` | `/collections` | Create a collection (fixes its embedding model) |
| `GET` | `/collections` | List collections |
| `GET` | `/collections/{name}/stats` | Vector count, size, distance, model |
| `DELETE` | `/collections/{name}` | Delete a collection and its vectors |
| `POST` | `/collections/{name}/index` | Index images by URL, path, or base64 |
| `POST` | `/collections/{name}/index/upload` | Index one uploaded file |
| `POST` | `/collections/{name}/index/folder` | Index every image in a mounted folder |
| `POST` | `/collections/{name}/search` | Search by URL, path, or base64 |
| `POST` | `/collections/{name}/search/upload` | Search by uploaded file |
| `POST` | `/collections/{name}/search/text` | Search with a text description |
| `POST` | `/collections/{name}/search/hybrid` | Search by image, adjusted by text |
| `POST` | `/collections/{name}/search/batch` | Search with several query images |
| `GET` | `/collections/{name}/images` | Page through indexed records |
| `GET` | `/collections/{name}/images/{id}` | Read one record |
| `DELETE` | `/collections/{name}/images/{id}` | Delete one record |

Request and response details, and every error code, are in the
[API reference](https://github.com/hoysengleang/open-vision-search/blob/main/docs/api-reference.md). Interactive docs are at `/docs`.

## Configuration

Copy `.env.example` to `.env`. Every setting is described in
[docs/configuration.md](https://github.com/hoysengleang/open-vision-search/blob/main/docs/configuration.md). The ones you're most likely to
touch:

- `ADMIN_API_KEY`: lets you create tenants over HTTP (`openvisionsearch
  create-tenant` doesn't need it).
- `DEMO_API_KEY`: set it to empty to turn the demo tenant off.
- `SOURCE_ROOT`: where catalogue folders must live.
- `DEFAULT_MODEL_NAME` / `DEFAULT_MODEL_PRETRAINED`: the CLIP model. Changing
  it makes old vectors unsearchable until the next sync re-embeds them; vectors
  from different models are never compared.
- `CORS_ALLOW_ORIGINS`: browser origins allowed to call the API.

## Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt        # the package, editable, plus test tools
DEMO_API_KEY=ovs_demo_local_only_key uvicorn openvisionsearch.main:app --reload
python -m pytest
ruff check openvisionsearch tests examples benchmarks scripts
python benchmarks/product_relevance.py     # before changing anything about ranking
```

The tests use a fake embedding model, so they run in seconds without
downloading weights. [CONTRIBUTING.md](https://github.com/hoysengleang/open-vision-search/blob/main/CONTRIBUTING.md) has the conventions, and
[docs/architecture.md](https://github.com/hoysengleang/open-vision-search/blob/main/docs/architecture.md) explains how the pieces fit.

## Documentation

- [Product specification](https://github.com/hoysengleang/open-vision-search/blob/main/docs/VISUAL_PRODUCT_SEARCH_SPEC.md): what this is meant to become
- [Catalogues and sync](https://github.com/hoysengleang/open-vision-search/blob/main/docs/catalogues.md)
- [API reference](https://github.com/hoysengleang/open-vision-search/blob/main/docs/api-reference.md)
- [Configuration](https://github.com/hoysengleang/open-vision-search/blob/main/docs/configuration.md)
- [Architecture](https://github.com/hoysengleang/open-vision-search/blob/main/docs/architecture.md) and [decision records](https://github.com/hoysengleang/open-vision-search/blob/main/docs/adr/)
- [Searching: framing, text, crops, detection](https://github.com/hoysengleang/open-vision-search/blob/main/docs/searching.md)
- [Deployment, including running without PyTorch](https://github.com/hoysengleang/open-vision-search/blob/main/docs/deployment.md)
- [Releasing to PyPI and GHCR](https://github.com/hoysengleang/open-vision-search/blob/main/docs/releasing.md)
- [Security model](https://github.com/hoysengleang/open-vision-search/blob/main/docs/security.md)
- [Roadmap](https://github.com/hoysengleang/open-vision-search/blob/main/docs/roadmap.md)

## Credits and licences

OpenVisionSearch is written and maintained by Leang
([@hoysengleang](https://github.com/hoysengleang)). The code is [MIT](https://github.com/hoysengleang/open-vision-search/blob/main/LICENSE).

No model weights are bundled. The default configuration downloads `ViT-B-32` /
`laion2b_s34b_b79k` through [OpenCLIP](https://github.com/mlfoundations/open_clip)
(MIT) on first use. Read its
[model card](https://huggingface.co/laion/CLIP-ViT-B-32-laion2B-s34B-b79K)
before relying on it in production.

The example catalogue photos come from Wikimedia Commons and are CC0. Each
one's author and source page is listed in
[openvisionsearch/demo/catalogue/ATTRIBUTION.md](https://github.com/hoysengleang/open-vision-search/blob/main/openvisionsearch/demo/catalogue/ATTRIBUTION.md). Product
names, brands and prices in the example are invented.
