# Configuration

All settings are environment variables. Copy the template and change what you
need:

```bash
cp .env.example .env
```

| Variable | Default | Description |
| --- | --- | --- |
| `APP_NAME` | `OpenVisionSearch` | Name shown in the docs and health response |
| `APP_ENV` | `development` | `production` refuses `DEMO_API_KEY` |
| `APP_VERSION` | package version | Version reported in the docs and OpenAPI schema |
| `APP_HOST` / `APP_PORT` | `0.0.0.0` / `8000` | Passed to uvicorn by the container command |
| `APP_DATA_DIR` | `data` | Where SQLite and other durable state live |
| `LOG_LEVEL` | `INFO` | Root log level |
| `LOG_JSON` | `true` | Structured JSON logs with credentials redacted |
| `SEARCH_ENGINE` | `native` | Engine behind `/v1`. `native` keeps vectors in SQLite and needs nothing else. `qdrant` can't serve `/v1` yet: the server starts with only the legacy API, and `/ready` returns 503. The legacy `/collections` API always uses `QDRANT_URL` |
| `API_PREFIX` | empty | Prefix applied to every route |
| `API_KEY` | empty | Legacy `/collections` API only: when set, those routes require `X-API-Key`. `/v1` uses tenant keys instead |
| `ADMIN_API_KEY` | empty | At least 16 characters. Registered at startup as the administrative key, which can call `POST /v1/tenants`. Changing it and restarting revokes the old value |
| `DEMO_API_KEY` | empty (`ovs_demo_local_only_key` in Compose) | At least 16 characters. Creates a `demo` tenant over the example catalogue and syncs it on first start. For local trials only; refused when `APP_ENV=production` |
| `DEMO_SOURCE_PATH` | `catalogue` | Folder under `SOURCE_ROOT` used as the demo tenant's catalogue |
| `CORS_ALLOW_ORIGINS` | `["*"]` | Browser origins allowed to call the API |
| `QDRANT_URL` | `http://qdrant:6333` | Qdrant endpoint |
| `QDRANT_API_KEY` | empty | Qdrant API key, if your instance needs one |
| `COLLECTION_METADATA_PATH` | `data/collections.json` | Where the collection→model registry is kept |
| `DEFAULT_EMBEDDING_PROVIDER` | `openclip` | Provider used when a collection does not name one |
| `DEFAULT_MODEL_NAME` | `ViT-B-32` | Default OpenCLIP architecture |
| `DEFAULT_MODEL_PRETRAINED` | `laion2b_s34b_b79k` | Default pretrained weights |
| `DEFAULT_VECTOR_SIZE` | `512` | Must match the model's output size |
| `DEFAULT_DISTANCE` | `cosine` | Distance metric for new collections |
| `IMAGE_FRAMING` | `crop` | `crop` is the stock CLIP centre crop and measured best on real photos; `pad` keeps the whole frame. See [searching](searching.md#image-framing) |
| `EMBED_VIEWS` | `1` | Views averaged per image; `3` trades speed for accuracy |
| `EMBED_BATCH_SIZE` | `16` | Images encoded per forward pass |
| `WARMUP_MODEL_ON_STARTUP` | `false` | Load model weights at boot instead of on first request |
| `ONNX_IMAGE_MODEL_PATH` | empty | Exported image encoder; required by the `onnx` provider |
| `ONNX_TEXT_MODEL_PATH` | empty | Exported text encoder; without it the `onnx` provider is image-only |
| `ONNX_TOKENIZER_PATH` | empty | The `tokenizer.json` that text encoder was exported with |
| `DETECTOR_PROVIDER` | `none` | Query-side object detector; `owlvit` enables `detect` |
| `DETECTOR_MODEL_PATH` | empty | Exported detector, required when `DETECTOR_PROVIDER` is set |
| `DETECTOR_TOKENIZER_PATH` | empty | The `tokenizer.json` that detector was exported with |
| `DETECTOR_PROMPTS` | `["a photo of an object"]` | What to look for when the caller does not say |
| `DETECTOR_MIN_SCORE` | `0.05` | Detector confidence below which a region is ignored |
| `MAX_QUERY_REGIONS` | `1` | Most regions searched per query; each costs a round trip |
| `ALLOWED_IMAGE_ROOT` | `/data/images` | Only paths inside this root can be read |
| `SOURCE_ROOT` | the bundled demo folder (`/sources` in Compose) | Every catalogue source folder must be inside this directory. Mount catalogues here read-only |
| `MAX_IMAGE_SIZE_MB` | `20` | Hard cap for uploads, downloads, and base64 |
| `MAX_IMAGE_PIXELS` | `40000000` | Decoded width x height ceiling, guarding decompression bombs |
| `MAX_REQUEST_BODY_MB` | `25` | Whole-request cap, enforced before the body is read |
| `ALLOWED_IMAGE_TYPES` | jpeg, png, webp | Accepted image MIME types |
| `URL_DOWNLOAD_TIMEOUT_SECONDS` | `10` | Timeout per image download |
| `MAX_REDIRECTS` | `3` | Redirects followed when downloading |
| `ALLOW_PRIVATE_URLS` | `false` | Allow private/internal hosts (leave off in production) |
| `EMBED_BATCH_SIZE` | `16` | Also sets peak indexing memory: batch size x image size |
| `DEFAULT_TOP_K` | `10` | Results returned when the caller does not ask |
| `MAX_TOP_K` | `100` | Largest `top_k` a caller may request |
| `TEXT_MATCH_WEIGHT` | `0.5` | `/v1` only: how much the photo-to-title match adds to the visual score. `0` turns it off |
| `SEARCH_CANDIDATE_MULTIPLIER` | `4` | Candidates fetched per region before duplicates are folded away |
