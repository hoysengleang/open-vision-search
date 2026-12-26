from fastapi import APIRouter, Depends, status

from openvisionsearch.api.tenant_auth import require_admin
from openvisionsearch.dependencies import get_catalogue_service
from openvisionsearch.schemas.v1 import TenantCreatedResponse, TenantCreateRequest
from openvisionsearch.services.catalogue_service import CatalogueService

router = APIRouter(prefix="/tenants", tags=["v1: tenants"])


@router.post(
    "",
    response_model=TenantCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a tenant and its first API key",
    dependencies=[Depends(require_admin)],
)
def create_tenant(
    request: TenantCreateRequest,
    service: CatalogueService = Depends(get_catalogue_service),
) -> TenantCreatedResponse:
    tenant, api_key = service.create_tenant(name=request.name)
    return TenantCreatedResponse(
        id=tenant.id,
        name=tenant.name,
        status=tenant.status.value,
        created_at=tenant.created_at,
        api_key=api_key,
    )
