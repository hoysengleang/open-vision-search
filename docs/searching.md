# Searching

## Image framing

The usual CLIP setup resizes the short side of an image and centre-crops it
(`IMAGE_FRAMING=crop`, the default). `pad` fits the whole image into the square
and pads the rest. Which one wins depends on the task, and we have measured
both.

**Real photos of other products of the same kind** (`benchmarks/product_relevance.py`,
28 CC0 shopper-style photos against the 37-product example catalogue, `/v1`):

| Framing | Title bonus | R@1 | R@4 | MRR |
| --- | --- | --- | --- | --- |
| `pad` | off | 0.68 | 0.75 | 0.731 |
| `crop` | off | 0.82 | 1.00 | 0.890 |
| `crop` (default) | 0.5 (default) | 0.89 | 1.00 | 0.929 |

This is what a shopper does: photograph something similar, not the catalogue
picture itself. Crop wins here, probably because it keeps the product large in
the frame and drops background, which matters more than seeing the edges.

**Degraded copies of the catalogue image itself** (`benchmarks/relevance.py`,
300 synthetic portrait products):

| Framing | Views | Recall@1 | Recall@5 | Index | Query |
| --- | --- | --- | --- | --- | --- |
| `crop` (stock CLIP) | 1 | 75.0% | 96.2% | 7 ms | 17 ms |
| `pad` | 1 | 90.0% | 100% | 6 ms | 16 ms |
| `pad` | 3 | 95.0% | 100% | 16 ms | 25 ms |

Here padding wins, because nothing is cut off a tall image. If your shoppers
mostly re-photograph the exact catalogue picture, or your products are tall
and thin, measure `pad` on your own photos.

`EMBED_VIEWS=3` also averages in extra views. On the real-photo set it did not
beat plain `crop` (R@1 0.86 vs 0.82, R@4 0.96 vs 1.00) and it doubles indexing
time, so it stays off.

Both settings change the vectors. On `/v1` the stored model version includes
them, so changing either makes the server re-sync every source at the next
start, and nothing old is compared with anything new. Each legacy collection
remembers the framing it was built with; changing the default does not affect
existing collections.

## The title bonus (`/v1`)

CLIP can also compare a photo with text. During sync, every product's title is
embedded as `a photo of <title>`. At search time, the visual shortlist (the
best `limit × SEARCH_CANDIDATE_MULTIPLIER` products by photo) is reordered by

```text
score = visual_score + TEXT_MATCH_WEIGHT × similarity(photo, "a photo of <title>")
```

It only reorders products the photo already resembles, so a well-named but
unrelated product can't jump in. Products without a title get no bonus. Set
`TEXT_MATCH_WEIGHT=0` to turn it off. It helps when titles say what the thing
is ("Enamel Camp Mug"). It does little for titles like "SKU-4471 V2".

## One collection, one model

Vectors from different models cannot be compared. A collection is pinned to the
model it was created with, and every later index and search call uses that
model. To switch models, create a new collection and re-index.

## Text and hybrid search

OpenCLIP puts images and text in the same vector space, so indexed images can
be searched by description without a second index:

```bash
# text only
curl -X POST http://localhost:8000/collections/products/search/text \
  -H 'Content-Type: application/json' \
  -d '{"query":"red running shoe with a white sole"}'

# an image adjusted by text: "this shoe, but blue"
curl -X POST http://localhost:8000/collections/products/search/hybrid \
  -H 'Content-Type: application/json' \
  -d '{"source":{"type":"url","value":"https://cdn.example.com/shoe.jpg"},"query":"but in blue","text_weight":0.3}'
```

Text-to-image scores are lower than image-to-image scores (about 0.2 to 0.35
for a good match, against 0.8 or more), so set `min_score` separately for each
endpoint. `GET /models` reports `supports_text` for each model.

## Searching part of a picture

A shopper's photo usually has a background, and embedding the whole frame
describes the table as much as the bag on it. There are two ways to narrow the
query. Both only affect the query, so indexed images are unchanged.

**Send a crop.** Coordinates are fractions of the image, so the same box works
for a thumbnail and the original:

```bash
curl -X POST http://localhost:8000/collections/products/search \
  -H 'Content-Type: application/json' \
  -d '{"source":{"type":"url","value":"https://example.com/photo.jpg"},"crop":{"x":0.31,"y":0.44,"width":0.22,"height":0.30}}'
```

On the upload endpoint, send the box as four form fields: `crop_x`, `crop_y`,
`crop_width`, `crop_height`.

**Let the server detect objects.** This is off by default. See
[Running without PyTorch](deployment.md#running-without-pytorch) for how to
export the detector.

```bash
curl -X POST http://localhost:8000/collections/products/search \
  -H 'Content-Type: application/json' \
  -d '{"source":{"type":"url","value":"https://example.com/photo.jpg"},"detect":true,"detect_prompt":["a handbag"]}'
```

Each detected region is searched, and each image keeps its best score. The
response lists the regions that were searched:

```json
{
  "results": [{"id": "SKU-001", "score": 0.91, "matched_query_region": 0}],
  "query_regions": [
    {"box": {"x": 0.13, "y": 0.23, "width": 0.25, "height": 0.49},
     "score": 0.73, "label": "a handbag"}
  ]
}
```

Things to know before turning detection on:

- **Say what you are looking for.** The detector has no fixed class list. On
  one test photo, `"a handbag"` scored 0.73, the default prompt scored 0.16,
  and `"an object"` found nothing. Pass `detect_prompt` when you can.
- **No detection is not an error.** The search falls back to the whole image
  and returns an empty `query_regions`.
- **More regions is not better.** A weak extra region can only raise the score
  of whatever it looks like. With a bag photographed next to a laptop, one
  region left the bag 0.257 ahead; adding a weak second region cut the lead to
  0.073. That is why `MAX_QUERY_REGIONS` defaults to 1.
- **It is slower.** Detection takes about 200 ms per query on CPU, so a search
  goes from about 25 ms to about 220 ms. A crop sent by the client costs
  nothing extra.
- **Measure it first.** Detection finds the right box, but it has not yet been
  shown to improve relevance on real catalogues. Run the benchmark below with
  `detect` off and on before using it in production.

Cluttered catalogue images are a separate problem that this does not solve:
each indexed image is still one vector. See
[ADR 0007](adr/0007-query-side-region-search.md).

## Measuring search quality

Accuracy depends on your catalogue, so measure it on your own images:

```bash
PYTHONPATH=. python benchmarks/relevance.py --image-dir ./data/images --catalogue 5000 --queries 200
```

The benchmark indexes the catalogue, queries it with degraded copies of each
image (cropped, rotated, recompressed, colour-shifted), and reports
Recall@1/5/10, MRR, and latency per stage. Run it before and after any model or
ranking change.

Compare Recall@1 only between runs on catalogues of the same size, since a
bigger catalogue has more chances for confusion. The built-in synthetic
catalogue tests the pipeline but does not predict results on real product
photos.
