import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from openvisionsearch.api.router import api_router
from openvisionsearch.core.config import Settings, get_settings
from openvisionsearch.core.errors import register_exception_handlers
from openvisionsearch.core.logging import configure_logging
from openvisionsearch.core.middleware import RequestBodySizeLimitMiddleware
from openvisionsearch.dependencies import (
    get_bootstrap_service,
    get_database,
    get_embedding_manager,
    get_image_loader,
    get_job_runner,
    product_api_available,
)

logger = logging.getLogger(__name__)

# Pinned so the docs page cannot change under a running deployment.
SCALAR_SCRIPT_URL = (
    "https://cdn.jsdelivr.net/npm/@scalar/api-reference@1.67.0/dist/browser/standalone.js"
)

DESCRIPTION = """
Self-hosted visual product search.

Connect a product catalogue, let the server index its images, and send a
shopper's photo to `/v1/search/image` to get visually similar **products**
back, each with its best-matching image and the merchant's own product link.

Every `/v1` call takes a tenant API key in `X-API-Key`. Vectors and metadata
are stored; original images and shoppers' photos are not.

The `/collections` endpoints are the earlier image-similarity API. They still
work, need Qdrant, and will be retired once `/v1` covers them.
"""


def register_api_reference(app: FastAPI, *, title: str) -> None:
    """Serve the OpenAPI schema through Scalar at ``/docs``."""
    page = f"""<!doctype html>
<html>
  <head>
    <title>{title} API</title>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
  </head>
  <body>
    <div id="app"></div>
    <script src="{SCALAR_SCRIPT_URL}"></script>
    <script>
      Scalar.createApiReference('#app', {{ url: '{app.openapi_url}' }})
    </script>
  </body>
</html>"""

    @app.get("/docs", include_in_schema=False)
    def api_reference() -> HTMLResponse:
        return HTMLResponse(page)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    # Built here, on one thread, so the sync worker and the warmup below share
    # one provider instead of racing to construct (and load) two.
    provider = get_embedding_manager().get_default_provider()
    if product_api_available():
        # Before warmup, so the demo sync is queued as early as possible; it
        # waits for the model on the worker thread instead of delaying startup.
        get_bootstrap_service().run()
    else:
        # Bootstrap only prepares /v1. The legacy API must still start.
        logger.warning(
            "SEARCH_ENGINE cannot serve the /v1 API; only the legacy API is available",
            extra={"search_engine": settings.search_engine},
        )
    if settings.warmup_model_on_startup:
        provider.warmup()
    try:
        yield
    finally:
        get_job_runner().shutdown()
        get_image_loader().close()
        get_database().close()


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    explicit_settings = settings
    settings = settings or get_settings()

    configure_logging(level=settings.log_level, json_output=settings.log_json)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=DESCRIPTION,
        docs_url=None,
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    register_api_reference(app, title=settings.app_name)

    if settings.cors_allow_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_allow_origins,
            allow_credentials=False,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.add_middleware(
        RequestBodySizeLimitMiddleware,
        max_body_bytes=settings.max_request_body_bytes,
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)

    if explicit_settings is not None:
        # Otherwise routes resolve Depends(get_settings) to the global settings
        # and silently ignore the ones passed in.
        app.dependency_overrides[get_settings] = lambda: explicit_settings

    return app


app = create_app()
