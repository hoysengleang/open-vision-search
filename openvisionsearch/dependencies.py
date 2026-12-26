"""Composition root for the FastAPI application.

Service classes take their collaborators explicitly and never build them at
import time. All wiring lives here, so routes have one place to depend on and
tests have one place to override.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from typing import Optional

from openvisionsearch.connectors import ConnectorFactory
from openvisionsearch.core.config import Settings, get_settings
from openvisionsearch.core.errors import ServiceUnavailableError
from openvisionsearch.db.database import Database
from openvisionsearch.detection.base import DetectorProvider
from openvisionsearch.detection.registry import get_detector_registry
from openvisionsearch.embedding.manager import EmbeddingManager
from openvisionsearch.embedding.registry import get_embedding_registry
from openvisionsearch.providers.qdrant_provider import (
    QdrantConnectionStatus,
    check_qdrant_connection,
    get_qdrant_client,
)
from openvisionsearch.search_engines import NativeSearchEngine, SearchEngine
from openvisionsearch.services.bootstrap_service import BootstrapService
from openvisionsearch.services.catalogue_service import CatalogueService
from openvisionsearch.services.catalogue_sync_service import CatalogueSyncService
from openvisionsearch.services.collection_metadata_service import (
    CollectionMetadataService,
)
from openvisionsearch.services.collection_service import CollectionService
from openvisionsearch.services.image_loader import ImageLoader
from openvisionsearch.services.indexing_service import IndexingService
from openvisionsearch.services.job_runner import JobRunner
from openvisionsearch.services.product_search_service import ProductSearchService
from openvisionsearch.services.search_service import SearchService
from openvisionsearch.services.vector_service import VectorService

__all__ = [
    "get_bootstrap_service",
    "get_catalogue_service",
    "get_collection_metadata_service",
    "get_collection_service",
    "get_connector_factory",
    "get_database",
    "get_detector_provider",
    "get_embedding_manager",
    "get_image_loader",
    "get_indexing_service",
    "get_job_runner",
    "get_product_search_service",
    "get_qdrant_client",
    "get_qdrant_probe",
    "get_search_engine",
    "get_search_service",
    "get_sync_service",
    "get_vector_service",
    "product_api_available",
]


@lru_cache
def get_embedding_manager() -> EmbeddingManager:
    return EmbeddingManager(
        settings=get_settings(),
        registry=get_embedding_registry(),
    )


@lru_cache
def get_detector_provider() -> Optional[DetectorProvider]:
    """The query-side object detector, or None when detection is switched off.

    Off is the default. The detector reads no stored state, so turning it on or
    off is a restart rather than a reindex.
    """
    settings: Settings = get_settings()
    if not settings.detection_enabled:
        return None

    provider_class = get_detector_registry().get(settings.detector_provider)
    return provider_class(
        model_path=settings.detector_model_path,
        tokenizer_path=settings.detector_tokenizer_path,
    )


@lru_cache
def get_collection_metadata_service() -> CollectionMetadataService:
    settings: Settings = get_settings()
    return CollectionMetadataService(settings.collection_metadata_path)


@lru_cache
def get_image_loader() -> ImageLoader:
    return ImageLoader(settings=get_settings())


def get_qdrant_probe() -> Callable[..., QdrantConnectionStatus]:
    """The Qdrant check itself, not a client.

    Creating a client contacts Qdrant and warns when it is missing, so only a
    caller that runs the check may cause one to be created.
    """
    return check_qdrant_connection


@lru_cache
def get_vector_service() -> VectorService:
    """The legacy /collections backend, which is always Qdrant."""
    return VectorService(qdrant_client=get_qdrant_client())


# /v1 product API ------------------------------------------------------------


@lru_cache
def get_database() -> Database:
    return Database.open(get_settings().database_path)


#: Engines that implement the SearchEngine contract, keyed by SEARCH_ENGINE.
SEARCH_ENGINE_BUILDERS = {
    "native": lambda database: NativeSearchEngine(
        database.connection, lock=database.lock
    ),
}


def product_api_available() -> bool:
    """Whether SEARCH_ENGINE names an engine that can serve the /v1 API."""
    return get_settings().search_engine in SEARCH_ENGINE_BUILDERS


@lru_cache
def get_search_engine() -> SearchEngine:
    engine = get_settings().search_engine
    try:
        build = SEARCH_ENGINE_BUILDERS[engine]
    except KeyError as exc:
        raise ServiceUnavailableError(
            message=(
                f"SEARCH_ENGINE={engine} cannot serve the /v1 API yet; "
                "use SEARCH_ENGINE=native"
            ),
            code="SEARCH_ENGINE_NOT_AVAILABLE",
            details={"engine": engine, "available": sorted(SEARCH_ENGINE_BUILDERS)},
        ) from exc
    return build(get_database())


@lru_cache
def get_connector_factory() -> ConnectorFactory:
    return ConnectorFactory(
        source_root=get_settings().source_root,
        image_loader=get_image_loader(),
    )


@lru_cache
def get_job_runner() -> JobRunner:
    return JobRunner()


@lru_cache
def get_sync_service() -> CatalogueSyncService:
    return CatalogueSyncService(
        database=get_database(),
        search_engine=get_search_engine(),
        embedding_manager=get_embedding_manager(),
        connector_factory=get_connector_factory(),
        image_loader=get_image_loader(),
    )


@lru_cache
def get_catalogue_service() -> CatalogueService:
    return CatalogueService(
        database=get_database(),
        connector_factory=get_connector_factory(),
        image_loader=get_image_loader(),
        sync_service=get_sync_service(),
        job_runner=get_job_runner(),
        api_prefix=get_settings().api_prefix,
    )


@lru_cache
def get_product_search_service() -> ProductSearchService:
    return ProductSearchService(
        settings=get_settings(),
        database=get_database(),
        search_engine=get_search_engine(),
        embedding_manager=get_embedding_manager(),
        image_loader=get_image_loader(),
        catalogue_service=get_catalogue_service(),
    )


@lru_cache
def get_bootstrap_service() -> BootstrapService:
    return BootstrapService(
        settings=get_settings(),
        database=get_database(),
        catalogue_service=get_catalogue_service(),
        embedding_manager=get_embedding_manager(),
    )


@lru_cache
def get_collection_service() -> CollectionService:
    return CollectionService(
        settings=get_settings(),
        qdrant_client=get_qdrant_client(),
        metadata_service=get_collection_metadata_service(),
        embedding_manager=get_embedding_manager(),
    )


@lru_cache
def get_indexing_service() -> IndexingService:
    return IndexingService(
        settings=get_settings(),
        metadata_service=get_collection_metadata_service(),
        image_loader=get_image_loader(),
        embedding_manager=get_embedding_manager(),
        vector_service=get_vector_service(),
    )


@lru_cache
def get_search_service() -> SearchService:
    return SearchService(
        settings=get_settings(),
        metadata_service=get_collection_metadata_service(),
        image_loader=get_image_loader(),
        embedding_manager=get_embedding_manager(),
        vector_service=get_vector_service(),
        detector=get_detector_provider(),
    )
