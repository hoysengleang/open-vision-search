from fastapi import APIRouter, Depends

from openvisionsearch.api.routes.collections import router as collections_router
from openvisionsearch.api.routes.demo import router as demo_router
from openvisionsearch.api.routes.health import router as health_router
from openvisionsearch.api.routes.images import router as images_router
from openvisionsearch.api.routes.index import router as index_router
from openvisionsearch.api.routes.models import router as models_router
from openvisionsearch.api.routes.search import router as search_router
from openvisionsearch.api.routes.v1 import v1_router
from openvisionsearch.core.security import require_api_key

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(demo_router)

# /v1 authenticates with tenant keys stored in SQLite, not with API_KEY.
api_router.include_router(v1_router)

# The legacy image API, kept until /v1 replaces it.

protected_router = APIRouter(dependencies=[Depends(require_api_key)])
protected_router.include_router(models_router)
protected_router.include_router(collections_router)
protected_router.include_router(index_router)
protected_router.include_router(search_router)
protected_router.include_router(images_router)

api_router.include_router(protected_router)
