"""Image hits collapse into one result per product, scored by its best image."""

from openvisionsearch.ranking import group_by_product
from openvisionsearch.search_engines.base import VectorHit


def hit(product_id: str, image_id: str, score: float) -> VectorHit:
    return VectorHit(
        vector_id=f"v-{image_id}", product_id=product_id, image_id=image_id, score=score
    )


def test_each_product_appears_once_with_its_best_image() -> None:
    matches = group_by_product(
        [
            hit("shoe", "shoe-side", 0.71),
            hit("bag", "bag-front", 0.80),
            hit("shoe", "shoe-front", 0.93),
        ]
    )

    assert [(m.product_id, m.image_id, m.score) for m in matches] == [
        ("shoe", "shoe-front", 0.93),
        ("bag", "bag-front", 0.80),
    ]


def test_ties_are_broken_deterministically() -> None:
    forward = group_by_product(
        [hit("b", "b1", 0.5), hit("a", "a2", 0.5), hit("a", "a1", 0.5)]
    )
    backward = group_by_product(
        [hit("a", "a1", 0.5), hit("a", "a2", 0.5), hit("b", "b1", 0.5)]
    )

    assert forward == backward
    assert [(m.product_id, m.image_id) for m in forward] == [("a", "a1"), ("b", "b1")]


def test_no_hits_means_no_products() -> None:
    assert group_by_product([]) == []
