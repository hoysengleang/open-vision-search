"""Catalogue sync: idempotent, hash-skipping, delete-aware, and never silent."""

from openvisionsearch.db.database import Database
from openvisionsearch.db.repositories import (
    ProductImageRepository,
    ProductRepository,
    VectorRepository,
)
from openvisionsearch.search_engines import NativeSearchEngine
from openvisionsearch.search_engines.base import VectorSearchRequest
from openvisionsearch.services.product_search_service import ProductFilters
from tests.v1_helpers import BLUE, DARK_RED, GREEN, RED, png_bytes, product, write_image


def search(v1, tenant_id: str, colour: tuple, **filters):
    return v1.search.search_image(
        tenant_id,
        image_bytes=png_bytes(colour),
        limit=10,
        filters=ProductFilters(**filters),
    )


def make_shop(v1):
    shop = v1.shop()
    shop.write(
        [
            product(
                "RED-SHOE",
                shop.image("red-front.png", RED),
                shop.image("red-side.png", DARK_RED),
                category="shoes",
                price=80,
                in_stock=True,
            ),
            product("BLUE-BAG", shop.image("blue.png", BLUE), category="bags", price=30),
            product(
                "GREEN-CAP", shop.image("green.png", GREEN), category="caps", price=20
            ),
        ]
    )
    return shop


def counts(v1, tenant_id: str) -> tuple:
    with v1.database.session() as connection:
        products = ProductRepository(connection, tenant_id=tenant_id).count()
        vectors = VectorRepository(connection, tenant_id=tenant_id).count()
    return products, vectors


def test_first_sync_indexes_every_product_and_image(v1) -> None:
    tenant_id, _ = v1.tenant()
    source_id = v1.source(tenant_id, make_shop(v1))

    job = v1.sync(tenant_id, source_id)

    assert job.status.value == "succeeded", job.error
    assert job.progress["products_created"] == 3
    assert job.progress["images_embedded"] == 4
    assert job.progress["errors"] == []
    assert counts(v1, tenant_id) == (3, 4)
    assert v1.catalogue.get_source(tenant_id, source_id).last_synced_at is not None


def test_a_second_sync_of_an_unchanged_catalogue_embeds_nothing(v1) -> None:
    tenant_id, _ = v1.tenant()
    source_id = v1.source(tenant_id, make_shop(v1))
    v1.sync(tenant_id, source_id)
    embedded_before = v1.embedding_manager.provider.embedded

    job = v1.sync(tenant_id, source_id)

    assert v1.embedding_manager.provider.embedded == embedded_before
    assert job.progress["products_unchanged"] == 3
    assert job.progress["images_unchanged"] == 4
    assert counts(v1, tenant_id) == (3, 4)


def test_a_metadata_change_updates_the_product_without_re_embedding(v1) -> None:
    tenant_id, _ = v1.tenant()
    shop = make_shop(v1)
    source_id = v1.source(tenant_id, shop)
    v1.sync(tenant_id, source_id)
    embedded_before = v1.embedding_manager.provider.embedded

    shop.write(
        [
            product(
                "RED-SHOE", "red-front.png", "red-side.png", category="shoes", price=60
            ),
            product("BLUE-BAG", "blue.png", category="bags", price=30),
            product("GREEN-CAP", "green.png", category="caps", price=20),
        ]
    )
    job = v1.sync(tenant_id, source_id)

    assert job.progress["products_updated"] == 1
    assert v1.embedding_manager.provider.embedded == embedded_before
    [result] = search(v1, tenant_id, RED, min_price=50, max_price=70).results
    assert result.product.external_id == "RED-SHOE"
    assert result.product.price == 60


def test_an_image_replaced_in_place_is_re_embedded(v1) -> None:
    tenant_id, _ = v1.tenant()
    shop = make_shop(v1)
    source_id = v1.source(tenant_id, shop)
    v1.sync(tenant_id, source_id)

    # Same path, new bytes: only the content hash can notice.
    write_image(shop.folder / "blue.png", RED)
    job = v1.sync(tenant_id, source_id)

    assert job.progress["images_embedded"] == 1
    assert job.progress["images_unchanged"] == 3
    assert counts(v1, tenant_id) == (3, 4), "the old vector must be replaced, not kept"
    top_two = {r.product.external_id for r in search(v1, tenant_id, RED).results[:2]}
    assert top_two == {"RED-SHOE", "BLUE-BAG"}


def test_a_product_removed_from_the_source_disappears_from_search(v1) -> None:
    tenant_id, _ = v1.tenant()
    shop = make_shop(v1)
    source_id = v1.source(tenant_id, shop)
    v1.sync(tenant_id, source_id)

    shop.write(
        [
            product("BLUE-BAG", "blue.png", category="bags"),
            product("GREEN-CAP", "green.png", category="caps"),
        ]
    )
    job = v1.sync(tenant_id, source_id)

    assert job.progress["products_deleted"] == 1
    assert counts(v1, tenant_id) == (2, 2)
    assert "RED-SHOE" not in {
        r.product.external_id for r in search(v1, tenant_id, RED).results
    }


def test_a_removed_image_takes_its_vector_with_it(v1) -> None:
    tenant_id, _ = v1.tenant()
    shop = make_shop(v1)
    source_id = v1.source(tenant_id, shop)
    v1.sync(tenant_id, source_id)

    shop.write(
        [
            product("RED-SHOE", "red-front.png", category="shoes", price=80),
            product("BLUE-BAG", "blue.png", category="bags", price=30),
            product("GREEN-CAP", "green.png", category="caps", price=20),
        ]
    )
    job = v1.sync(tenant_id, source_id)

    assert job.progress["images_removed"] == 1
    assert counts(v1, tenant_id) == (3, 3)


def test_an_unidentifiable_line_blocks_deletions_for_that_run(v1) -> None:
    tenant_id, _ = v1.tenant()
    shop = make_shop(v1)
    source_id = v1.source(tenant_id, shop)
    v1.sync(tenant_id, source_id)

    # RED-SHOE's line got corrupted. It might still exist, so nothing is deleted.
    shop.write(
        [
            product("BLUE-BAG", "blue.png", category="bags"),
            product("GREEN-CAP", "green.png", category="caps"),
        ],
        raw_lines=['{"id": "RED-SHOE", "images": ["red-front.png"'],
    )
    job = v1.sync(tenant_id, source_id)

    assert job.status.value == "succeeded"
    assert job.progress["products_deleted"] == 0
    assert "could not be identified" in job.progress["deletions_skipped"]
    assert counts(v1, tenant_id)[0] == 3


def test_an_invalid_known_product_keeps_its_previous_version(v1) -> None:
    tenant_id, _ = v1.tenant()
    shop = make_shop(v1)
    source_id = v1.source(tenant_id, shop)
    v1.sync(tenant_id, source_id)

    shop.write(
        [
            product("RED-SHOE", "red-front.png", price="eighty"),
            product("BLUE-BAG", "blue.png", category="bags"),
            product("GREEN-CAP", "green.png", category="caps"),
        ]
    )
    job = v1.sync(tenant_id, source_id)

    assert job.progress["products_failed"] == 1
    assert job.progress["products_deleted"] == 0
    assert search(v1, tenant_id, RED).results[0].product.external_id == "RED-SHOE"


def test_a_missing_image_is_reported_and_the_rest_still_index(v1) -> None:
    tenant_id, _ = v1.tenant()
    shop = v1.shop()
    shop.write(
        [
            product("P", shop.image("ok.png", RED), "missing.png"),
            product("Q", "not-an-image.png"),
        ]
    )
    (shop.folder / "not-an-image.png").write_text("hello")
    source_id = v1.source(tenant_id, shop)

    job = v1.sync(tenant_id, source_id)

    assert job.status.value == "succeeded"
    assert job.progress["images_embedded"] == 1
    assert job.progress["images_failed"] == 2
    failed = {error["image"] for error in job.progress["errors"]}
    assert failed == {"missing.png", "not-an-image.png"}
    product_q = v1.catalogue.get_product(tenant_id, _product_id(v1, tenant_id, "Q"))
    assert product_q[1][0].embedding_status.value == "failed"
    assert "INVALID_IMAGE" in product_q[1][0].error


def test_a_missing_source_folder_fails_the_job_with_a_reason(v1) -> None:
    tenant_id, _ = v1.tenant()
    shop = make_shop(v1)
    source_id = v1.source(tenant_id, shop)
    (shop.folder / "catalogue.jsonl").unlink()

    job = v1.sync(tenant_id, source_id)

    assert job.status.value == "failed"
    assert "manifest" in job.error
    assert v1.catalogue.get_source(tenant_id, source_id).status.value == "error"


def test_a_new_model_version_re_embeds_and_old_vectors_are_never_searched(v1) -> None:
    tenant_id, _ = v1.tenant()
    source_id = v1.source(tenant_id, make_shop(v1))
    v1.sync(tenant_id, source_id)

    v1.embedding_manager.model_version = "fake:colour@v2"
    assert search(v1, tenant_id, RED).results == [], (
        "v1 vectors must not answer v2 queries"
    )

    job = v1.sync(tenant_id, source_id)

    assert job.progress["images_embedded"] == 4
    assert search(v1, tenant_id, RED).results[0].product.external_id == "RED-SHOE"


def test_the_index_survives_a_restart(v1, tmp_path) -> None:
    tenant_id, _ = v1.tenant()
    source_id = v1.source(tenant_id, make_shop(v1))
    v1.sync(tenant_id, source_id)

    reopened = Database.open(tmp_path / "app.db")
    engine = NativeSearchEngine(reopened.connection, lock=reopened.lock)
    hits = engine.search(
        VectorSearchRequest(
            tenant_id=tenant_id,
            model_version=v1.embedding_manager.model_version,
            vector=[1.0, 0.1, 0.1, 0.05],
            limit=1,
        )
    )
    reopened.close()

    assert hits and hits[0].product_id == _product_id(v1, tenant_id, "RED-SHOE")


def test_replaying_a_sync_keeps_product_ids_stable(v1) -> None:
    tenant_id, _ = v1.tenant()
    source_id = v1.source(tenant_id, make_shop(v1))
    v1.sync(tenant_id, source_id)
    first = _product_id(v1, tenant_id, "RED-SHOE")

    v1.sync(tenant_id, source_id)

    assert _product_id(v1, tenant_id, "RED-SHOE") == first
    with v1.database.session() as connection:
        images = ProductImageRepository(connection, tenant_id=tenant_id).list_for_product(
            first
        )
    assert [image.source_uri for image in images] == ["red-front.png", "red-side.png"]


def _product_id(v1, tenant_id: str, external_id: str) -> str:
    with v1.database.session() as connection:
        products = ProductRepository(connection, tenant_id=tenant_id)
        return next(p.id for p in products.list() if p.external_id == external_id)
