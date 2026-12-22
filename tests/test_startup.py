"""The server starts with every accepted SEARCH_ENGINE."""

import pytest
from fastapi.testclient import TestClient

from openvisionsearch import dependencies
from openvisionsearch.core.config import get_settings
from openvisionsearch.main import create_app


def clear_cached_services() -> None:
    get_settings.cache_clear()
    for name in dependencies.__all__:
        cache_clear = getattr(getattr(dependencies, name), "cache_clear", None)
        if cache_clear is not None:
            cache_clear()


@pytest.fixture
def start(monkeypatch, tmp_path):
    """Run the real startup, wired from the environment, without the model."""

    def build(**environment) -> TestClient:
        settings = {
            "APP_DATA_DIR": str(tmp_path),
            "COLLECTION_METADATA_PATH": str(tmp_path / "collections.json"),
            "WARMUP_MODEL_ON_STARTUP": "false",
            "ADMIN_API_KEY": "admin-key-for-tests-only",
            **environment,
        }
        for name in ("API_KEY", "API_PREFIX", "DEMO_API_KEY"):
            monkeypatch.setenv(name, "")
        for name, value in settings.items():
            monkeypatch.setenv(name, value)
        clear_cached_services()
        return TestClient(create_app())

    yield build
    clear_cached_services()


def test_the_legacy_api_starts_with_qdrant_selected(start) -> None:
    with start(SEARCH_ENGINE="qdrant") as client:
        collections = client.get("/collections")
        ready = client.get("/ready")

    assert collections.status_code == 200
    assert ready.status_code == 503
    assert ready.json()["error"]["code"] == "SEARCH_ENGINE_NOT_AVAILABLE"


def test_the_native_engine_still_bootstraps(start) -> None:
    with start(SEARCH_ENGINE="native") as client:
        ready = client.get("/ready")
        tenant = client.post(
            "/v1/tenants",
            json={"name": "Shop"},
            headers={"X-API-Key": "admin-key-for-tests-only"},
        )

    assert ready.status_code == 200
    assert tenant.status_code == 201
