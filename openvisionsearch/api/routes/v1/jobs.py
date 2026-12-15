from fastapi import APIRouter, Depends

from openvisionsearch.api.routes.v1._responses import job_response
from openvisionsearch.api.tenant_auth import get_tenant_id
from openvisionsearch.dependencies import get_catalogue_service
from openvisionsearch.schemas.v1 import JobResponse
from openvisionsearch.services.catalogue_service import CatalogueService

router = APIRouter(prefix="/jobs", tags=["v1: sources"])


@router.get("/{job_id}", response_model=JobResponse, summary="Get a sync job's progress")
def get_job(
    job_id: str,
    tenant_id: str = Depends(get_tenant_id),
    service: CatalogueService = Depends(get_catalogue_service),
) -> JobResponse:
    return job_response(service.get_job(tenant_id, job_id))
