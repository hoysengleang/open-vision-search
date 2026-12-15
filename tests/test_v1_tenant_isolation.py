"""Two tenants on one server cannot see, search, or touch each other's data.

Every id below is real and belongs to tenant A. Tenant B must get the same
answer it would get for an id that does not exist.
"""

import pytest

from tests.v1_helpers import RED, png_bytes, product


@pytest.fixture
def two_shops(v1):
    tenant_a, key_a = v1.tenant("A")
    tenant_b, key_b = v1.tenant("B")

    shop_a = v1.shop("shop-a")
    shop_a.write([product("A-RED", shop_a.image("red.png", RED))])
    source_a = v1.source(tenant_a, shop_a)
    job_a = v1.sync(tenant_a, source_a)

    client = v1.client()
    search_a = client.post(
        "/v1/search/image",
        files={"image": ("q.png", png_bytes(RED), "image/png")},
        headers={"X-API-Key": key_a},
    ).json()
    hit = search_a["results"][0]
    return {
        "client": client,
        "key_b": key_b,
        "tenant_b": tenant_b,
        "source_a": source_a,
        "job_a": job_a.id,
        "product_a": hit["product"]["id"],
        "image_a": hit["matched_image"]["id"],
        "search_a": search_a["search_id"],
    }


def as_b(shops, method, path, **kwargs):
    return getattr(shops["client"], method)(
        path, headers={"X-API-Key": shops["key_b"]}, **kwargs
    )


@pytest.mark.parametrize(
    ("method", "path", "code"),
    [
        ("get", "/v1/sources/{source_a}", "SOURCE_NOT_FOUND"),
        ("post", "/v1/sources/{source_a}/sync", "SOURCE_NOT_FOUND"),
        ("get", "/v1/jobs/{job_a}", "JOB_NOT_FOUND"),
        ("get", "/v1/products/{product_a}", "PRODUCT_NOT_FOUND"),
        ("get", "/v1/products/{product_a}/images/{image_a}", "PRODUCT_NOT_FOUND"),
        ("post", "/v1/search/products/{product_a}/similar", "PRODUCT_NOT_FOUND"),
    ],
)
def test_another_tenants_ids_look_like_missing_ids(two_shops, method, path, code) -> None:
    response = as_b(two_shops, method, path.format(**two_shops))

    assert response.status_code == 404
    assert response.json()["error"]["code"] == code


def test_feedback_cannot_target_another_tenants_search(two_shops) -> None:
    response = as_b(
        two_shops,
        "post",
        f"/v1/search/{two_shops['search_a']}/feedback",
        json={"event": "relevant"},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "SEARCH_NOT_FOUND"


def test_feedback_cannot_name_another_tenants_product(v1, two_shops) -> None:
    shop_b = v1.shop("shop-b")
    shop_b.write([product("B-RED", shop_b.image("red.png", RED))])
    v1.sync(two_shops["tenant_b"], v1.source(two_shops["tenant_b"], shop_b))
    search_b = as_b(
        two_shops,
        "post",
        "/v1/search/image",
        files={"image": ("q.png", png_bytes(RED), "image/png")},
    ).json()

    response = as_b(
        two_shops,
        "post",
        f"/v1/search/{search_b['search_id']}/feedback",
        json={"event": "click", "product_id": two_shops["product_a"]},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PRODUCT_NOT_FOUND"


def test_a_search_never_returns_another_tenants_products(two_shops) -> None:
    response = as_b(
        two_shops,
        "post",
        "/v1/search/image",
        files={"image": ("q.png", png_bytes(RED), "image/png")},
    )

    assert response.status_code == 200
    assert response.json()["results"] == []
    assert as_b(two_shops, "get", "/v1/products").json()["total"] == 0
    assert as_b(two_shops, "get", "/v1/sources").json() == {"sources": []}
