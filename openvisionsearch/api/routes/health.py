"""Liveness and readiness endpoints, plus an opt-in Qdrant connectivity probe."""

from typing import Any

from fastapi import APIRouter, Depends, Query

from openvisionsearch.core.config import Settings, get_settings
from openvisionsearch.core.errors import ServiceUnavailableError
from openvisionsearch.db.database import Database
from openvisionsearch.dependencies import (
    get_database,
    get_qdrant_client,
    get_search_engine,
)
from openvisionsearch.providers.qdrant_provider import check_qdrant_connection
from openvisionsearch.schemas.system import HealthResponse
from openvisionsearch.schemas.v1 import ReadinessResponse
from openvisionsearch.search_engines import SearchEngine

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    response_model_exclude_none=True,
    summary="Health check",
)
def health_check(
    include_qdrant: bool = Query(
        default=False,
        description="Also report whether Qdrant is reachable.",
    ),
    settings: Settings = Depends(get_settings),
    qdrant_client: Any = Depends(get_qdrant_client),
) -> HealthResponse:
    qdrant_status = None
    if include_qdrant:
        qdrant_status = check_qdrant_connection(
            client=qdrant_client,
            settings=settings,
        ).to_dict()

    return HealthResponse(
        app_name=settings.app_name,
        status="ok",
        search_engine=settings.search_engine,
        qdrant=qdrant_status,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness check",
    responses={503: {"description": "The database or search engine is unavailable"}},
)
def readiness_check(
    database: Database = Depends(get_database),
    engine: SearchEngine = Depends(get_search_engine),
) -> ReadinessResponse:
    """Whether this instance can serve /v1 searches right now."""
    with database.session():
        health = engine.health()
    if not health.healthy:
        raise ServiceUnavailableError(
            message="The search engine is not ready",
            code="NOT_READY",
            details={"engine": health.name, "detail": health.detail},
        )
    return ReadinessResponse(status="ready", search_engine=health.name, database="ok")
