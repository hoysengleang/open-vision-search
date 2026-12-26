"""The /v1 API end to end over HTTP: connect, sync, search, feedback."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from openvisionsearch.core.config import Settings
from openvisionsearch.db.repositories import JobRepository
from openvisionsearch.main import create_app
from openvisionsearch.models import Job, JobType
from tests.v1_helpers import BLUE, DARK_RED, GREEN, RED, png_bytes, product


@pytest.fixture
def shop_api(v1):
    """A tenant with a synced four-product catalogue, and an HTTP client."""
    tenant_id, api_key = v1.tenant()
    shop = v1.shop()
    shop.write(
        [
            product(
                "RED-SHOE",
                shop.image("red-front.png", RED),
                shop.image("red-side.png", DARK_RED),
                title="Red Shoe",
                category="shoes",
                price=80,
                in_stock=True,
                source_url="https://shop.example/red-shoe",
            ),
            product(
                "RED-CAP",
                shop.image("red-cap.png", (200, 40, 40)),
                category="caps",
                price=15,
                in_stock=False,
            ),
            product("BLUE-BAG", shop.image("blue.png", BLUE), category="bags", price=30),
            product(
                "GREEN-CAP", shop.image("green.png", GREEN), category="caps", price=20
            ),
        ]
    )
    client = v1.client()
    client.headers["X-API-Key"] = api_key
    response = client.post(
        "/v1/sources", json={"name": "Main", "config": {"path": "shop"}}
    )
    assert response.status_code == 201, response.text
    source_id = response.json()["id"]
    sync = client.post(f"/v1/sources/{source_id}/sync")
    assert sync.status_code == 202, sync.text
    return client, source_id, sync.json(), tenant_id


def search(client, colour, **form):
    return client.post(
        "/v1/search/image",
        files={"image": ("photo.png", png_bytes(colour), "image/png")},
        data={key: str(value) for key, value in form.items()},
    )


def test_every_v1_route_needs_a_key(v1) -> None:
    client = v1.client()

    for method, path in [
        ("get", "/v1/sources"),
        ("get", "/v1/products"),
        ("get", "/v1/jobs/job_x"),
        ("post", "/v1/search/products/p/similar"),
    ]:
        response = getattr(client, method)(path)
        assert response.status_code == 401, path
        assert response.json()["error"]["code"] == "UNAUTHORIZED"

    response = client.get("/v1/sources", headers={"X-API-Key": "ovs_wrong"})
    assert response.status_code == 401


def test_sync_job_reports_progress(shop_api) -> None:
    client, source_id, job, _ = shop_api

    assert job["status"] == "succeeded"
    assert job["progress"]["products_created"] == 4
    assert client.get(f"/v1/jobs/{job['id']}").json()["status"] == "succeeded"

    source = client.get(f"/v1/sources/{source_id}").json()
    assert source["status"] == "ready"
    assert source["last_job"]["id"] == job["id"]
    assert client.get("/v1/sources").json()["sources"][0]["id"] == source_id


def test_a_second_sync_while_one_is_queued_is_refused(v1, shop_api) -> None:
    client, source_id, _, tenant_id = shop_api
    with v1.database.write() as connection:
        JobRepository(connection, tenant_id=tenant_id).create(
            Job(
                id="job_stuck",
                tenant_id=tenant_id,
                type=JobType.SYNC_SOURCE,
                source_id=source_id,
            )
        )

    response = client.post(f"/v1/sources/{source_id}/sync")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SYNC_ALREADY_RUNNING"
    assert response.json()["error"]["details"]["job_id"] == "job_stuck"


def test_image_search_returns_each_product_once_with_its_best_image(shop_api) -> None:
    client, *_ = shop_api

    response = search(client, RED, limit=10)

    assert response.status_code == 200, response.text
    body = response.json()
    ids = [result["product"]["external_id"] for result in body["results"]]
    assert ids[0] == "RED-SHOE"
    assert len(ids) == len(set(ids)) == 4, "two red shoe images must still be one result"
    best = body["results"][0]
    assert best["matched_image"]["url"].endswith(best["matched_image"]["id"])
    assert best["product"]["source_url"] == "https://shop.example/red-shoe"
    assert -1 <= best["score"] <= 1
    assert body["search_id"].startswith("search_")
    assert body["model_version"] == "fake:colour@v1"
    scores = [result["score"] for result in body["results"]]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"category": "caps"}, ["RED-CAP", "GREEN-CAP"]),
        ({"in_stock": "true"}, ["RED-SHOE"]),
        ({"min_price": 20, "max_price": 40}, ["BLUE-BAG", "GREEN-CAP"]),
    ],
)
def test_filters_are_strict(shop_api, filters, expected) -> None:
    client, *_ = shop_api

    body = search(client, RED, **filters).json()

    assert sorted(r["product"]["external_id"] for r in body["results"]) == sorted(
        expected
    )


def test_a_crop_searches_only_that_region(shop_api) -> None:
    from io import BytesIO

    from PIL import Image

    client, *_ = shop_api
    # Blue on the left, green on the right: the crop decides the answer.
    photo = Image.new("RGB", (200, 100), BLUE)
    photo.paste(Image.new("RGB", (100, 100), GREEN), (100, 0))
    buffer = BytesIO()
    photo.save(buffer, format="PNG")

    response = client.post(
        "/v1/search/image",
        files={"image": ("photo.png", buffer.getvalue(), "image/png")},
        data={"crop_x": "0.5", "crop_y": "0", "crop_width": "0.5", "crop_height": "1"},
    )

    assert response.json()["results"][0]["product"]["external_id"] == "GREEN-CAP"


@pytest.mark.parametrize(
    ("form", "code"),
    [
        ({"limit": 51}, "LIMIT_TOO_LARGE"),
        ({"min_price": 50, "max_price": 10}, "INVALID_PRICE_RANGE"),
        ({"crop_x": 0.1}, "INCOMPLETE_CROP"),
    ],
)
def test_bad_search_requests_are_explained(shop_api, form, code) -> None:
    client, *_ = shop_api

    response = search(client, RED, **form)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == code


def test_a_mislabelled_upload_is_judged_by_its_content(shop_api) -> None:
    client, *_ = shop_api

    # PNG bytes in a file called .jpg, as phones and chat apps often send.
    response = client.post(
        "/v1/search/image",
        files={"image": ("IMG_0001.jpg", png_bytes(RED), "image/jpeg")},
    )

    assert response.status_code == 200, response.text
    assert response.json()["results"][0]["product"]["external_id"] == "RED-SHOE"


def test_a_file_that_is_not_an_image_is_rejected(shop_api) -> None:
    client, *_ = shop_api

    response = client.post(
        "/v1/search/image",
        files={"image": ("photo.png", b"<html>nope</html>", "image/png")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_IMAGE"


def test_image_search_does_not_block_the_event_loop(v1, shop_api, monkeypatch) -> None:
    client, *_ = shop_api
    search_image = v1.search.search_image
    on_event_loop = []

    def spy(*args, **kwargs):
        try:
            asyncio.get_running_loop()
            on_event_loop.append(True)
        except RuntimeError:
            on_event_loop.append(False)
        return search_image(*args, **kwargs)

    monkeypatch.setattr(v1.search, "search_image", spy)

    assert search(client, RED).status_code == 200
    assert on_event_loop == [False]


def test_similar_products_exclude_the_product_itself(shop_api) -> None:
    client, *_ = shop_api
    red_shoe = search(client, RED).json()["results"][0]["product"]["id"]

    response = client.post(f"/v1/search/products/{red_shoe}/similar", json={"limit": 2})

    assert response.status_code == 200, response.text
    ids = [r["product"]["external_id"] for r in response.json()["results"]]
    assert len(ids) == 2
    assert ids[0] == "RED-CAP"
    assert "RED-SHOE" not in ids


def test_similar_products_work_without_a_body(shop_api) -> None:
    client, *_ = shop_api
    red_shoe = search(client, RED).json()["results"][0]["product"]["id"]

    assert client.post(f"/v1/search/products/{red_shoe}/similar").status_code == 200


def test_similar_to_an_unknown_product_is_a_404(shop_api) -> None:
    client, *_ = shop_api

    response = client.post("/v1/search/products/prod_nope/similar")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PRODUCT_NOT_FOUND"


def test_product_lookup_and_listing(shop_api) -> None:
    client, *_ = shop_api

    listing = client.get("/v1/products", params={"limit": 2}).json()
    assert listing["total"] == 4
    assert len(listing["products"]) == 2
    assert listing["products"][0]["image_url"]

    shoe_id = search(client, RED).json()["results"][0]["product"]["id"]
    shoe = client.get(f"/v1/products/{shoe_id}").json()
    assert shoe["title"] == "Red Shoe"
    assert [image["position"] for image in shoe["images"]] == [0, 1]
    assert {image["embedding_status"] for image in shoe["images"]} == {"ready"}


def test_product_images_are_served_from_the_source(shop_api) -> None:
    client, *_ = shop_api
    result = search(client, RED).json()["results"][0]

    response = client.get(result["matched_image"]["url"])

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.content.startswith(b"\x89PNG")


def test_feedback_is_recorded_against_a_search(shop_api) -> None:
    client, *_ = shop_api
    body = search(client, RED).json()
    product_id = body["results"][0]["product"]["id"]

    response = client.post(
        f"/v1/search/{body['search_id']}/feedback",
        json={"event": "click", "product_id": product_id, "position": 1},
    )

    assert response.status_code == 201, response.text
    assert response.json()["event"] == "click"

    unknown = client.post("/v1/search/search_nope/feedback", json={"event": "relevant"})
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "SEARCH_NOT_FOUND"

    bad_event = client.post(
        f"/v1/search/{body['search_id']}/feedback", json={"event": "buy"}
    )
    assert bad_event.status_code == 422


def test_duplicate_source_names_are_refused(shop_api) -> None:
    client, *_ = shop_api

    response = client.post(
        "/v1/sources", json={"name": "Main", "config": {"path": "shop"}}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SOURCE_NAME_TAKEN"


def test_only_the_admin_key_creates_tenants(v1) -> None:
    v1.bootstrap().register_admin_key("admin-key-for-tests-only")
    _, tenant_key = v1.tenant()
    client = v1.client()

    refused = client.post(
        "/v1/tenants", json={"name": "X"}, headers={"X-API-Key": tenant_key}
    )
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "ADMIN_KEY_REQUIRED"

    created = client.post(
        "/v1/tenants",
        json={"name": "New Shop"},
        headers={"X-API-Key": "admin-key-for-tests-only"},
    )
    assert created.status_code == 201
    new_key = created.json()["api_key"]
    assert new_key.startswith("ovs_")
    assert client.get("/v1/sources", headers={"X-API-Key": new_key}).json() == {
        "sources": []
    }

    # The admin key owns no catalogue, so it cannot stand in for a tenant.
    admin_search = client.get(
        "/v1/sources", headers={"X-API-Key": "admin-key-for-tests-only"}
    )
    assert admin_search.status_code == 401
    assert admin_search.json()["error"]["code"] == "TENANT_KEY_REQUIRED"


def test_readiness(v1) -> None:
    response = v1.client().get("/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "search_engine": "native",
        "database": "ok",
    }


def test_the_demo_page_is_served_without_credentials(v1) -> None:
    response = v1.client().get("/demo")

    assert response.status_code == 200
    assert "OpenVisionSearch" in response.text
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


def test_the_demo_page_follows_the_api_prefix() -> None:
    client = TestClient(create_app(Settings(API_PREFIX="/visual-search")))

    response = client.get("/visual-search/demo")

    assert response.status_code == 200
    # Every call goes through the helper that adds the prefix.
    assert 'api("/v1' not in response.text
    assert 'api(prefix + "/v1" + path' in response.text
