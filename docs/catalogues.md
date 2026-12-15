# Catalogues and sync

A catalogue source is a folder under `SOURCE_ROOT` that holds a JSON Lines
manifest and, usually, the images it refers to. Mount it read-only; sync only
reads it.

```text
my-shop/
├── catalogue.jsonl
└── images/
    ├── shoe-123-front.jpg
    └── shoe-123-side.jpg
```

Register it with `{"type": "local_manifest", "config": {"path": "my-shop"}}`.
Add `"manifest": "products.jsonl"` if the file has a different name.

## The manifest

One JSON object per line. Blank lines are ignored.

| Field | Required | Type | Notes |
| --- | --- | --- | --- |
| `id` | yes | string | Your product id. It must be stable: sync matches on it |
| `images` | yes | list of strings | Paths relative to the folder, or `http(s)` URLs. Order matters: the first is the product's main image |
| `title`, `description`, `category`, `brand`, `currency` | no | string | `category` and `brand` are exact-match filters |
| `price` | no | number | Not negative. Used by `min_price` / `max_price` |
| `in_stock` | no | boolean | Used by `in_stock` |
| `attributes` | no | object | Anything else, e.g. `{"color": "black", "size": "42"}` |
| `source_url` | no | string | Your product page. Must be `http` or `https` |

Unknown top-level fields are rejected rather than ignored, so a typo like
`"in_stok"` shows up in the job report instead of silently doing nothing. Put
custom values under `attributes`.

URL images go through the same checks as everything else: private and internal
addresses are refused unless `ALLOW_PRIVATE_URLS=true`, redirects are
re-checked at every hop, and size and pixel limits apply.

## What a sync does

| The manifest… | Sync… |
| --- | --- |
| has a new product | indexes it |
| changes a product's fields but not its images | updates the product without re-embedding |
| replaces an image file with different bytes, same name | re-embeds that image and replaces its vector |
| adds, removes or reorders images | embeds the new ones, deletes the vectors of removed ones |
| no longer lists a product | removes it from search (the row is kept as a tombstone so old feedback still resolves) |
| has an invalid line with a readable `id` | reports it and keeps the product's previous version |
| has a line it can't identify at all (broken JSON, no `id`) | reports it and **deletes nothing** on that run, because it can't tell whether a live product's line is the broken one |
| lists an image that is missing or not an image | reports the image as failed and indexes the product's other images |

Image changes are detected by hashing the bytes, not by name or timestamp.
Each product is written in one transaction, so a crash halfway through leaves
every product either fully old or fully new.

Changing the embedding model (or `IMAGE_FRAMING` / `EMBED_VIEWS`, which change
the vectors too) changes the model version stored with every vector. Searches
only compare vectors of the current version, so after such a change, run a sync
to re-embed. Until then, searches return nothing rather than wrong answers.

## Reading a job report

```json
{
  "status": "succeeded",
  "progress": {
    "products_seen": 120, "products_created": 2, "products_updated": 5,
    "products_unchanged": 112, "products_failed": 1, "products_deleted": 0,
    "images_embedded": 9, "images_unchanged": 230, "images_failed": 1, "images_removed": 0,
    "deletions_skipped": null,
    "errors": [
      {"message": "\"price\" must be a number", "external_id": "SHOE-9", "reference": "line 14"},
      {"message": "INVALID_IMAGE: Could not read image file", "external_id": "BAG-2", "image": "images/bag-2.jpg"}
    ],
    "errors_total": 2
  }
}
```

A job `succeeds` when it ran to the end, even if some records failed. Those
failures are listed in `errors`, which keeps the first 100. `errors_total` is
always the full count. A job `fails` only when the source can't be read at all,
for example when the folder isn't mounted. `error` then says why.

Only one sync runs per source at a time. Sync jobs run on a single background
thread inside the API process. If the process restarts mid-sync, the job is
marked failed at the next start; request it again. See
[ADR 0008](adr/0008-shared-connection-and-in-process-jobs.md).
