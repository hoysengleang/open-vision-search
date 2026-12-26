# 0009: Manifest sync is a snapshot; images are served from the source

**Status:** Accepted · 2026-12-15 · Clarifies Sections 11, 14 and 16

## Context

Section 11 defines a connector contract built around a change feed
(`iter_changes`, `checkpoint`). A JSON Lines manifest has no change feed: each
version of the file is the whole catalogue. Section 16 asks that deleted
products disappear promptly, and that a failed run never corrupts the index.

Section 14 returns `matched_image.url` as `/v1/products/{id}/images/{id}`,
while the project rule is to never store original images.

## Decision

**Snapshots.** A connector marks its pages `complete_snapshot` when they list
every live product. Sync deletes products missing from a complete snapshot,
with two exceptions. A line that failed validation but named its `id` keeps
that product's previous version. A line that couldn't be identified at all
cancels every deletion for that run, and the job reports why in
`deletions_skipped`. A future change-feed connector sends explicit `delete`
changes and never sets `complete_snapshot`.

**Content hashes.** Product hashes cover the searchable fields and the ordered
image references. Image hashes are taken from the bytes read on each run, so a
file replaced under the same name is re-embedded. Reading every image on every
sync costs I/O. That is accepted for correctness, but decoding and embedding
happen only for changed bytes.

**Model version.** The stored version string includes framing and view count
(`openclip:ViT-B-32@laion2b_s34b_b79k+pad+views1`), because both change the
vectors. A changed setting therefore re-embeds on the next sync instead of
mixing incompatible vectors.

**Image serving.** `GET /v1/products/{id}/images/{id}` reads the image from the
source on each request, checks it decodes as an image, and returns the bytes
with `nosniff`. Nothing is copied into server storage. Images listed as
`http(s)` URLs are redirected to instead of proxied.

**Upload filenames.** For `/v1/search/image`, the uploaded file's name is
ignored and the format comes from its bytes. Phones and chat apps often send
PNGs named `.jpg`. Rejecting those would hurt real shoppers and add no safety,
because the allowed-format check still applies to the decoded format.

## Consequences

- A broken manifest can make a run delete nothing. It never deletes the wrong
  product.
- Large catalogues re-read every image per sync. A connector with a real change
  feed avoids that; a cheaper fingerprint (size plus mtime) could be added for
  local files later, behind a setting.
- Serving images needs the source to stay mounted. That matches how a merchant
  already hosts the originals.
