# OpenVisionSearch

[![CI](https://github.com/hoysengleang/open-vision-search/actions/workflows/ci.yml/badge.svg)](https://github.com/hoysengleang/open-vision-search/actions/workflows/ci.yml)
[![CodeQL](https://github.com/hoysengleang/open-vision-search/actions/workflows/codeql.yml/badge.svg)](https://github.com/hoysengleang/open-vision-search/actions/workflows/codeql.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.9–3.12](https://img.shields.io/badge/python-3.9%E2%80%933.12-blue.svg)](pyproject.toml)

Self-hosted visual search for product catalogues. Index your product images,
then find similar products from a photo, a text description, or both, over a
plain HTTP API.

Only vectors and metadata are stored, never the original images.

```text
image → OpenCLIP → vector → nearest-neighbour search → similar images
```

**Status:** pre-1.0. The `/collections` API below works today and returns one
result per image. A product-level `/v1` API (one result per product, catalogue
connectors, no Qdrant requirement) is in progress; see the
[roadmap](docs/roadmap.md).

## Quickstart

```bash
docker compose up --build
```

Put the images you want to index in `./data/images`. The container sees them at
`/data/images`. API docs are at http://localhost:8000/docs.

Create a collection:

```bash
curl -X POST http://localhost:8000/collections \
  -H 'Content-Type: application/json' \
  -d '{"name":"products"}'
```

Index an image:

```bash
curl -X POST http://localhost:8000/collections/products/index \
  -H 'Content-Type: application/json' \
  -d '{"images":[{"id":"shoe_001","source":{"type":"url","value":"https://cdn.example.com/shoe.jpg"},"metadata":{"name":"Blue Shoe","category":"shoes"}}]}'
```

Search with a photo:

```bash
curl -X POST http://localhost:8000/collections/products/search/upload \
  -F 'image=@query.jpg' -F 'top_k=10'
```

Or search with text:

```bash
curl -X POST http://localhost:8000/collections/products/search/text \
  -H 'Content-Type: application/json' \
  -d '{"query":"blue running shoe","top_k":10}'
```

More examples in curl, Python, JavaScript, and PHP are in [`examples/`](examples/).

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Liveness; `?include_qdrant=true` also checks Qdrant |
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

Request and response details are in the [API reference](docs/api-reference.md).

## Image sources

| Source | How to send it |
| --- | --- |
| Public URL | `{"type":"url","value":"https://…"}` |
| S3, R2, MinIO, Spaces, Supabase | Create a signed URL in your backend and send it as a `url` source |
| Upload | `multipart/form-data` to `/index/upload` or `/search/upload` |
| Local path | `{"type":"path","value":"/data/images/a.jpg"}` (a path inside the container) |
| Folder | `POST /collections/{name}/index/folder` with a folder under `ALLOWED_IMAGE_ROOT` |
| Base64 | `{"type":"base64","value":"/9j/4AAQ…"}` without a `data:` prefix |

See [image sources](docs/image-sources.md) and
[storage strategy](docs/storage-strategy.md) for private buckets.

## Configuration

Copy `.env.example` to `.env` and edit it. Every setting is listed in
[docs/configuration.md](docs/configuration.md). The ones you are most likely to
change:

- `API_KEY`: require an `X-API-Key` header on every route except `/health`
- `CORS_ALLOW_ORIGINS`: browser origins allowed to call the API
- `DEFAULT_MODEL_NAME` / `DEFAULT_MODEL_PRETRAINED`: the OpenCLIP model for new collections
- `IMAGE_FRAMING`: `pad` (default) keeps the whole photo; see [searching](docs/searching.md#image-framing)

## Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
python -m pytest
```

To measure search quality on your own images, see
[Measuring search quality](docs/searching.md#measuring-search-quality).

## Documentation

- [Product specification](docs/VISUAL_PRODUCT_SEARCH_SPEC.md)
- [Architecture](docs/architecture.md)
- [API reference](docs/api-reference.md)
- [Configuration](docs/configuration.md)
- [Searching: framing, text, crops, detection](docs/searching.md)
- [Deployment, including running without PyTorch](docs/deployment.md)
- [Security model](docs/security.md)
- [Roadmap](docs/roadmap.md)
- [Contributing](CONTRIBUTING.md)

## Model licensing

OpenVisionSearch does not ship model weights. The default configuration
downloads `ViT-B-32` / `laion2b_s34b_b79k` through
[OpenCLIP](https://github.com/mlfoundations/open_clip) (MIT) at runtime. Read
the [model card](https://huggingface.co/laion/CLIP-ViT-B-32-laion2B-s34B-b79K)
for its training data and limitations before using it in production.

## License

[MIT](LICENSE)
