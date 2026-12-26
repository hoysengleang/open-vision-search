from functools import partial

import pytest
from fastapi.testclient import TestClient

from openvisionsearch.dependencies import get_embedding_manager, get_qdrant_probe
from openvisionsearch.embedding.base import EmbeddingModelMetadata
from openvisionsearch.main import app
from openvisionsearch.providers import qdrant_provider


class FakeQdrantInfo:
    version = "1.12.0"


class FakeQdrantClient:
    def __init__(self, *, fails: bool = False) -> None:
        self.fails = fails

    def info(self):
        if self.fails:
            raise ConnectionError("connection refused")
        return FakeQdrantInfo()


class FakeEmbeddingManager:
    def get_default_model_metadata(self) -> EmbeddingModelMetadata:
        return EmbeddingModelMetadata(
            provider="openclip",
            model_name="ViT-B-32",
            model_pretrained="laion2b_s34b_b79k",
            vector_size=512,
        )

    def list_available_models(self):
        return [self.get_default_model_metadata()]


def use_qdrant(client: FakeQdrantClient) -> None:
    app.dependency_overrides[get_qdrant_probe] = lambda: partial(
        qdrant_provider.check_qdrant_connection, client=client
    )


@pytest.fixture
def created_clients(monkeypatch):
    """Records each Qdrant client the app creates, starting with none cached."""
    created = []

    def create():
        created.append(FakeQdrantClient())
        return created[-1]

    monkeypatch.setattr(qdrant_provider, "create_qdrant_client", create)
    qdrant_provider.get_qdrant_client.cache_clear()
    yield created
    qdrant_provider.get_qdrant_client.cache_clear()


def test_health_does_not_touch_qdrant_by_default(created_clients) -> None:
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["search_engine"] == "native"
    assert "qdrant" not in body, "the probe must be opt-in"
    assert created_clients == [], "creating a client already contacts Qdrant"


def test_health_creates_a_qdrant_client_when_requested(created_clients) -> None:
    client = TestClient(app)

    body = client.get("/health", params={"include_qdrant": "true"}).json()

    assert body["qdrant"]["status"] == "ok"
    assert len(created_clients) == 1


def test_health_reports_qdrant_when_requested() -> None:
    use_qdrant(FakeQdrantClient())
    client = TestClient(app)

    body = client.get("/health", params={"include_qdrant": "true"}).json()

    assert body["status"] == "ok"
    assert body["qdrant"]["status"] == "ok"
    assert body["qdrant"]["version"] == "1.12.0"


def test_health_reports_unavailable_qdrant_without_failing() -> None:
    use_qdrant(FakeQdrantClient(fails=True))
    client = TestClient(app)

    response = client.get("/health", params={"include_qdrant": "true"})

    assert response.status_code == 200
    assert response.json()["qdrant"]["status"] == "unavailable"


def test_models_endpoint_lists_the_default_model() -> None:
    app.dependency_overrides[get_embedding_manager] = FakeEmbeddingManager
    client = TestClient(app)

    body = client.get("/models").json()

    assert body["default_model"]["model_name"] == "ViT-B-32"
    assert body["default_model"]["is_default"] is True
    assert body["models"][0]["vector_size"] == 512
