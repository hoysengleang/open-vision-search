"""Native engine behaviour that only shows up with many products or odd filters."""

import pytest

from openvisionsearch.db import transaction
from openvisionsearch.db.repositories import (
    ProductImageRepository,
    ProductRepository,
    SourceRepository,
    TenantRepository,
)
from openvisionsearch.models import Product, ProductImage, Source, Tenant, VectorRecord
from openvisionsearch.search_engines import NativeSearchEngine
from openvisionsearch.search_engines.base import VectorSearchRequest

MODEL = "test:scale@1"


@pytest.fixture
def engine(db):
    return NativeSearchEngine(db)


def add_products(db, engine, products: list[dict]) -> None:
    with transaction(db):
        if TenantRepository(db).get("t") is None:
            TenantRepository(db).create(Tenant(id="t", name="T"))
            SourceRepository(db, tenant_id="t").create(
                Source(id="s", tenant_id="t", type="test", name="S")
            )
        records = []
        for spec in products:
            product_id = spec["id"]
            ProductRepository(db, tenant_id="t").upsert(
                Product(
                    id=product_id,
                    tenant_id="t",
                    source_id="s",
                    external_id=product_id,
                    content_hash="h",
                    category=spec.get("category"),
                    price=spec.get("price"),
                    attributes=spec.get("attributes", {}),
                )
            )
            ProductImageRepository(db, tenant_id="t").upsert(
                ProductImage(
                    id=f"{product_id}-img",
                    tenant_id="t",
                    product_id=product_id,
                    source_uri="a.jpg",
                )
            )
            records.append(
                VectorRecord(
                    id=f"v-{product_id}",
                    tenant_id="t",
                    product_id=product_id,
                    image_id=f"{product_id}-img",
                    model_version=MODEL,
                    dimension=2,
                    vector=spec.get("vector", [1.0, 0.0]),
                )
            )
    engine.upsert(records)


def search(engine, limit=10, **filters):
    return engine.search(
        VectorSearchRequest(
            tenant_id="t",
            model_version=MODEL,
            vector=[1.0, 0.0],
            limit=limit,
            filters=filters,
        )
    )


def test_thousands_of_products_search_and_filter(db, engine) -> None:
    """Older SQLite builds cap a query at 999 parameters; nothing may depend on it."""
    add_products(
        db,
        engine,
        [
            {
                "id": f"p{i:05d}",
                "category": "a" if i % 2 else "b",
                "vector": [1.0, i / 3000],
            }
            for i in range(2_500)
        ],
    )

    assert [hit.product_id for hit in search(engine, limit=3)] == [
        "p00000",
        "p00001",
        "p00002",
    ]
    assert {hit.product_id[-1] for hit in search(engine, limit=200, category="a")} <= set(
        "13579"
    )
    assert len(search(engine, limit=2_500)) == 2_500


def test_equal_scores_break_ties_by_vector_id_even_at_the_cut_off(db, engine) -> None:
    add_products(db, engine, [{"id": f"p{i}"} for i in (3, 1, 4, 0, 2)])

    assert [hit.product_id for hit in search(engine, limit=3)] == ["p0", "p1", "p2"]


def test_a_range_on_a_text_field_matches_nothing(db, engine) -> None:
    add_products(db, engine, [{"id": "p", "category": "shoes", "price": 5.0}])

    assert search(engine, category={"gt": 1}) == []
    assert [hit.product_id for hit in search(engine, price={"lt": 10})] == ["p"]


def test_attribute_ranges_only_match_numbers(db, engine) -> None:
    add_products(
        db,
        engine,
        [
            {"id": "number", "attributes": {"size": 42}},
            {"id": "boolean", "attributes": {"size": True}},
            {"id": "text", "attributes": {"size": "42"}},
            {"id": "missing"},
        ],
    )

    assert [
        hit.product_id for hit in search(engine, **{"attributes.size": {"gte": 1}})
    ] == ["number"]
    assert [hit.product_id for hit in search(engine, **{"attributes.size": "42"})] == [
        "text"
    ]


def test_attribute_names_cannot_inject_json_path_syntax(engine) -> None:
    with pytest.raises(ValueError):
        search(engine, **{'attributes.a"b': "x"})
