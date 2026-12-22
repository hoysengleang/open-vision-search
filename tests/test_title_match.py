"""The title bonus: product titles reorder the visual shortlist, never replace it."""

import pytest

from openvisionsearch.db.repositories import TextVectorRepository
from openvisionsearch.services.product_search_service import ProductFilters
from tests.v1_helpers import ColourWordsProvider, V1Harness, png_bytes, product

GREY = (128, 128, 128)
REDDISH_GREY = (150, 110, 110)


@pytest.fixture
def harness(tmp_path):
    """Build a harness whose fake model also embeds titles, with extra settings."""
    created = []

    def build(**settings):
        folder = tmp_path / f"harness-{len(created)}"
        folder.mkdir()
        created.append(V1Harness(folder, provider=ColourWordsProvider(), **settings))
        return created[-1]

    yield build
    for built in created:
        built.close()


def two_grey_hats(v1):
    tenant_id, _ = v1.tenant()
    shop = v1.shop()
    shop.write(
        [
            # Identical photos: only the title can tell them apart.
            product("A-HAT", shop.image("a.png", GREY), title="Blue Hat"),
            product("B-HAT", shop.image("b.png", GREY), title="Red Hat"),
            product("C-HAT", shop.image("c.png", GREY)),
        ]
    )
    source_id = v1.source(tenant_id, shop)
    return tenant_id, source_id, shop


def search(v1, tenant_id, colour=REDDISH_GREY):
    return v1.search.search_image(
        tenant_id, image_bytes=png_bytes(colour), limit=3, filters=ProductFilters()
    )


def test_the_title_breaks_a_visual_tie(harness) -> None:
    v1 = harness()
    tenant_id, source_id, _ = two_grey_hats(v1)
    v1.sync(tenant_id, source_id)

    results = search(v1, tenant_id).results

    assert [r.product.external_id for r in results][0] == "B-HAT"
    assert len({r.visual_score for r in results}) == 1, "the photos really are identical"
    assert results[0].score > results[0].visual_score


def test_a_weight_of_zero_turns_the_bonus_off(harness) -> None:
    v1 = harness(TEXT_MATCH_WEIGHT=0)
    tenant_id, source_id, _ = two_grey_hats(v1)
    v1.sync(tenant_id, source_id)

    results = search(v1, tenant_id).results

    assert all(r.score == r.visual_score for r in results)
    # A pure visual tie, broken by product id as always; the title plays no part.
    assert [r.product.id for r in results] == sorted(r.product.id for r in results)


def test_titles_are_embedded_once_and_follow_changes(harness) -> None:
    v1 = harness()
    tenant_id, source_id, shop = two_grey_hats(v1)

    first = v1.sync(tenant_id, source_id)
    second = v1.sync(tenant_id, source_id)
    shop.write(
        [
            product("A-HAT", "a.png", title="Green Hat"),
            product("B-HAT", "b.png"),
            product("C-HAT", "c.png"),
        ]
    )
    third = v1.sync(tenant_id, source_id)

    assert first.progress["titles_embedded"] == 2
    assert second.progress["titles_embedded"] == 0
    assert second.progress["products_unchanged"] == 3
    assert third.progress["titles_embedded"] == 1
    with v1.database.session() as connection:
        stored = TextVectorRepository(connection, tenant_id=tenant_id).matrix_for(
            [p.id for p in v1.catalogue.list_products(tenant_id, limit=10, offset=0)[0]],
            v1.embedding_manager.model_version,
        )
    assert len(stored) == 1, "B-HAT lost its title, so its old title vector must go"


def test_a_failed_title_embedding_drops_the_old_title(harness, monkeypatch) -> None:
    v1 = harness()
    tenant_id, source_id, shop = two_grey_hats(v1)
    v1.sync(tenant_id, source_id)
    shop.write(
        [
            product("A-HAT", "a.png", title="Blue Hat"),
            product("B-HAT", "b.png", title="Green Hat"),
            product("C-HAT", "c.png"),
        ]
    )

    def fail(text):
        raise RuntimeError("model unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(v1.embedding_manager.provider, "embed_text", fail)
        failed = v1.sync(tenant_id, source_id)

    products = v1.catalogue.list_products(tenant_id, limit=10, offset=0)[0]
    ids = {p.external_id: p.id for p in products}

    def titled() -> set:
        with v1.database.session() as connection:
            vectors = TextVectorRepository(connection, tenant_id=tenant_id)
            return {
                external_id
                for external_id, product_id in ids.items()
                if vectors.text_hash(product_id, v1.embedding_manager.model_version)
            }

    assert failed.progress["titles_embedded"] == 0
    assert titled() == {"A-HAT"}, "B-HAT must not keep scoring as a red hat"

    retried = v1.sync(tenant_id, source_id)

    assert retried.progress["titles_embedded"] == 1
    assert titled() == {"A-HAT", "B-HAT"}


def test_the_bonus_never_brings_in_a_product_outside_the_filters(harness) -> None:
    v1 = harness()
    tenant_id, _ = v1.tenant()
    shop = v1.shop()
    shop.write(
        [
            product(
                "RED-SHOE", shop.image("r.png", GREY), title="Red Shoe", category="shoes"
            ),
            product(
                "GREY-BAG", shop.image("g.png", GREY), title="Grey Bag", category="bags"
            ),
        ]
    )
    v1.sync(tenant_id, v1.source(tenant_id, shop))

    results = v1.search.search_image(
        tenant_id,
        image_bytes=png_bytes(REDDISH_GREY),
        limit=5,
        filters=ProductFilters(category="bags"),
    ).results

    assert [r.product.external_id for r in results] == ["GREY-BAG"]
