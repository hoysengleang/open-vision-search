"""Shared wiring for /v1 tests: real storage and engine, a fake embedding model.

The fake model embeds an image as its average colour, so "visually similar"
is predictable: a red query finds the red products first.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from fastapi.testclient import TestClient
from PIL import Image

from openvisionsearch.connectors import ConnectorFactory
from openvisionsearch.core.config import Settings, get_settings
from openvisionsearch.db.database import Database
from openvisionsearch.dependencies import (
    get_catalogue_service,
    get_database,
    get_product_search_service,
    get_search_engine,
)
from openvisionsearch.embedding.base import EmbeddingProvider
from openvisionsearch.main import app
from openvisionsearch.search_engines import NativeSearchEngine
from openvisionsearch.services.bootstrap_service import BootstrapService
from openvisionsearch.services.catalogue_service import CatalogueService
from openvisionsearch.services.catalogue_sync_service import CatalogueSyncService
from openvisionsearch.services.image_loader import ImageLoader
from openvisionsearch.services.job_runner import InlineJobRunner
from openvisionsearch.services.product_search_service import ProductSearchService

RED = (220, 30, 30)
DARK_RED = (170, 20, 20)
BLUE = (30, 60, 220)
GREEN = (30, 180, 60)


class ColourEmbeddingProvider(EmbeddingProvider):
    provider_name = "fake"

    def __init__(self) -> None:
        super().__init__(model_name="colour", model_pretrained="v1", vector_size=4)
        self.embedded = 0

    def embed_image(self, image: Image.Image) -> list[float]:
        self.embedded += 1
        red, green, blue = image.convert("RGB").resize((1, 1)).getpixel((0, 0))
        return [red / 255, green / 255, blue / 255, 0.05]


class ColourWordsProvider(ColourEmbeddingProvider):
    """Also embeds text, by the colour words in it, into the same space."""

    supports_text = True
    WORDS = {"red": [1.0, 0.0, 0.0], "green": [0.0, 1.0, 0.0], "blue": [0.0, 0.0, 1.0]}

    def __init__(self) -> None:
        super().__init__()
        self.texts: list[str] = []

    def embed_text(self, text: str) -> list[float]:
        self.texts.append(text)
        for word, vector in self.WORDS.items():
            if word in text.lower():
                return [*vector, 0.05]
        return [0.3, 0.3, 0.3, 1.0]


class FakeEmbeddingManager:
    def __init__(self, provider=None) -> None:
        self.provider = provider or ColourEmbeddingProvider()
        self.model_version = "fake:colour@v1"

    def get_default_provider(self) -> ColourEmbeddingProvider:
        return self.provider

    def default_model_version(self) -> str:
        return self.model_version


def write_image(path: Path, colour: tuple, size: int = 64) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (size, size), colour).save(path)


def png_bytes(colour: tuple, size: int = 64) -> bytes:
    from io import BytesIO

    buffer = BytesIO()
    Image.new("RGB", (size, size), colour).save(buffer, format="PNG")
    return buffer.getvalue()


@dataclass
class Shop:
    """A catalogue folder under the source root."""

    root: Path
    name: str

    @property
    def folder(self) -> Path:
        return self.root / self.name

    def write(self, products: list, *, raw_lines: Optional[list] = None) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(product) for product in products]
        lines.extend(raw_lines or [])
        (self.folder / "catalogue.jsonl").write_text("\n".join(lines) + "\n")

    def image(self, relative: str, colour: tuple) -> str:
        write_image(self.folder / relative, colour)
        return relative


def product(external_id: str, *images: str, **fields) -> dict:
    return {"id": external_id, "images": list(images), **fields}


class V1Harness:
    def __init__(self, tmp_path: Path, *, provider=None, **settings) -> None:
        self.source_root = tmp_path / "sources"
        self.source_root.mkdir()
        self.settings = Settings(
            APP_DATA_DIR=tmp_path,
            SOURCE_ROOT=self.source_root,
            DEFAULT_TOP_K=10,
            MAX_TOP_K=50,
            **settings,
        )
        self.database = Database.open(tmp_path / "app.db")
        self.engine = NativeSearchEngine(
            self.database.connection, lock=self.database.lock
        )
        self.image_loader = ImageLoader(settings=self.settings)
        self.embedding_manager = FakeEmbeddingManager(provider)
        self.connector_factory = ConnectorFactory(
            source_root=self.source_root, image_loader=self.image_loader
        )
        self.sync_service = CatalogueSyncService(
            database=self.database,
            search_engine=self.engine,
            embedding_manager=self.embedding_manager,
            connector_factory=self.connector_factory,
            image_loader=self.image_loader,
        )
        self.catalogue = CatalogueService(
            database=self.database,
            connector_factory=self.connector_factory,
            image_loader=self.image_loader,
            sync_service=self.sync_service,
            job_runner=InlineJobRunner(),
        )
        self.search = ProductSearchService(
            settings=self.settings,
            database=self.database,
            search_engine=self.engine,
            embedding_manager=self.embedding_manager,
            image_loader=self.image_loader,
            catalogue_service=self.catalogue,
        )

    def bootstrap(self, settings: Optional[Settings] = None) -> BootstrapService:
        return BootstrapService(
            settings=settings or self.settings,
            database=self.database,
            catalogue_service=self.catalogue,
            embedding_manager=self.embedding_manager,
        )

    def shop(self, name: str = "shop") -> Shop:
        return Shop(root=self.source_root, name=name)

    def tenant(self, name: str = "Shop") -> tuple[str, str]:
        tenant, api_key = self.catalogue.create_tenant(name=name)
        return tenant.id, api_key

    def source(self, tenant_id: str, shop: Shop, name: str = "Main") -> str:
        return self.catalogue.create_source(
            tenant_id,
            source_type="local_manifest",
            name=name,
            config={"path": shop.name},
        ).id

    def sync(self, tenant_id: str, source_id: str):
        return self.catalogue.request_sync(tenant_id, source_id)

    def client(self) -> TestClient:
        app.dependency_overrides[get_settings] = lambda: self.settings
        app.dependency_overrides[get_database] = lambda: self.database
        app.dependency_overrides[get_search_engine] = lambda: self.engine
        app.dependency_overrides[get_catalogue_service] = lambda: self.catalogue
        app.dependency_overrides[get_product_search_service] = lambda: self.search
        return TestClient(app)

    def close(self) -> None:
        self.image_loader.close()
        self.database.close()
