"""The /v1 product search API. Every route resolves its tenant from the key."""

from fastapi import APIRouter

from openvisionsearch.api.routes.v1.jobs import router as jobs_router
from openvisionsearch.api.routes.v1.products import router as products_router
from openvisionsearch.api.routes.v1.search import router as search_router
from openvisionsearch.api.routes.v1.sources import router as sources_router
from openvisionsearch.api.routes.v1.tenants import router as tenants_router

v1_router = APIRouter(prefix="/v1")
v1_router.include_router(tenants_router)
v1_router.include_router(sources_router)
v1_router.include_router(jobs_router)
v1_router.include_router(products_router)
v1_router.include_router(search_router)

__all__ = ["v1_router"]
