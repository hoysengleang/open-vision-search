"""Turn image-level vector hits into product-level results."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from openvisionsearch.search_engines.base import VectorHit


@dataclass(frozen=True)
class ProductMatch:
    product_id: str
    #: The image that matched best, shown to the shopper as the reason.
    image_id: str
    #: Cosine similarity of that image, in [-1, 1]. Not a percentage.
    score: float


def group_by_product(hits: Iterable[VectorHit]) -> list[ProductMatch]:
    """Keep each product once, scored by its strongest image.

    ``visual_score(product) = max(similarity(query, image_i))``, as the
    specification defines it. Ties break on product id so the order is stable.
    """
    best: dict[str, VectorHit] = {}
    for hit in hits:
        current = best.get(hit.product_id)
        if current is None or (hit.score, current.image_id) > (
            current.score,
            hit.image_id,
        ):
            best[hit.product_id] = hit

    matches = [
        ProductMatch(product_id=hit.product_id, image_id=hit.image_id, score=hit.score)
        for hit in best.values()
    ]
    matches.sort(key=lambda match: (-match.score, match.product_id))
    return matches
