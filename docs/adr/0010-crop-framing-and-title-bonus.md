# 0010: Centre-crop framing and a title bonus, chosen by measurement

**Status:** Accepted · 2026-12-15 · Implements part of the Section 13 reranking formula

## Context

The default framing was `pad`. It was chosen on a synthetic benchmark where
each query was a degraded copy of a catalogue image. Shoppers don't send
copies of catalogue pictures: they photograph something similar. Section 13
asks that reranking weights be configurable, that visual similarity stay the
main signal, and that every ranking change be checked against a versioned
relevance set.

## Decision

`benchmarks/product_relevance.py` with `benchmarks/product_queries/` is that
relevance set: 28 CC0 photos of products that are not in the example
catalogue. Each is labelled with the product types that count as correct. It
runs through the real sync and search code.

| Framing | Views | Title weight | R@1 | R@4 | MRR |
| --- | --- | --- | --- | --- | --- |
| pad | 1 | 0 | 0.68 | 0.75 | 0.731 |
| pad | 3 | 0 | 0.79 | 0.96 | 0.853 |
| crop | 3 | 0 | 0.86 | 0.96 | 0.903 |
| crop | 1 | 0 | 0.82 | 1.00 | 0.890 |
| crop | 1 | 0.25 | 0.82 | 0.96 | 0.885 |
| **crop** | **1** | **0.5** | **0.89** | **1.00** | **0.929** |
| crop | 1 | 1.0 | 0.89 | 1.00 | 0.932 |

(Rows other than the first, fourth and sixth were measured with the same
queries and model in an offline harness, before the bonus was wired into the
service.)

- `IMAGE_FRAMING` defaults to `crop`.
- During sync, each product title is embedded as `a photo of <title>`, stored
  in `product_text_vectors`, and skipped while the prompt's hash is unchanged.
- Search takes the visual shortlist (`limit × SEARCH_CANDIDATE_MULTIPLIER`
  products), adds `TEXT_MATCH_WEIGHT × similarity(photo, title)` (default
  0.5), and cuts to `limit`. Results expose both `score` and `visual_score`.

0.5 is where gains flattened. A larger weight scored marginally higher here,
but the example titles are unusually descriptive, so the smaller one is the
safer default.

## Consequences

- The model version string includes framing, so upgraded servers re-sync every
  source at the next start ([ADR 0009](0009-snapshot-sync-and-image-serving.md),
  `BootstrapService.resync_outdated_sources`).
- The bonus can only reorder products the photo already resembles, and it never
  overrides a filter.
- The set is small and the catalogue is easy. It catches regressions; it does
  not predict accuracy on someone else's catalogue. Growing it is on the roadmap.
