from fastapi import APIRouter, Depends, status

from openvisionsearch.api.routes.v1._responses import job_response, source_response
from openvisionsearch.api.tenant_auth import get_tenant_id
from openvisionsearch.dependencies import get_catalogue_service
from openvisionsearch.schemas.v1 import (
    JobResponse,
    SourceCreateRequest,
    SourceListResponse,
    SourceResponse,
)
from openvisionsearch.services.catalogue_service import CatalogueService

router = APIRouter(prefix="/sources", tags=["v1: sources"])


@router.post(
    "",
    response_model=SourceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a catalogue source",
)
def create_source(
    request: SourceCreateRequest,
    tenant_id: str = Depends(get_tenant_id),
    service: CatalogueService = Depends(get_catalogue_service),
) -> SourceResponse:
    source = service.create_source(
        tenant_id,
        source_type=request.type,
        name=request.name,
        config=request.config,
    )
    return source_response(source)


@router.get("", response_model=SourceListResponse, summary="List catalogue sources")
def list_sources(
    tenant_id: str = Depends(get_tenant_id),
    service: CatalogueService = Depends(get_catalogue_service),
) -> SourceListResponse:
    return SourceListResponse(
        sources=[
            source_response(source, service.latest_job(tenant_id, source.id))
            for source in service.list_sources(tenant_id)
        ]
    )


@router.get(
    "/{source_id}",
    response_model=SourceResponse,
    summary="Get a source and its latest sync job",
)
def get_source(
    source_id: str,
    tenant_id: str = Depends(get_tenant_id),
    service: CatalogueService = Depends(get_catalogue_service),
) -> SourceResponse:
    source = service.get_source(tenant_id, source_id)
    return source_response(source, service.latest_job(tenant_id, source.id))


@router.post(
    "/{source_id}/sync",
    response_model=JobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start synchronising a source",
)
def sync_source(
    source_id: str,
    tenant_id: str = Depends(get_tenant_id),
    service: CatalogueService = Depends(get_catalogue_service),
) -> JobResponse:
    return job_response(service.request_sync(tenant_id, source_id))
