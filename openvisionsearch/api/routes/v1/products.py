from fastapi import APIRouter, Depends, Query
from fastapi.responses import RedirectResponse, Response

from openvisionsearch.api.routes.v1._responses import product_response, product_summary
from openvisionsearch.api.tenant_auth import get_tenant_id
from openvisionsearch.dependencies import get_catalogue_service
from openvisionsearch.schemas.v1 import (
    ProductListItem,
    ProductListResponse,
    ProductResponse,
)
from openvisionsearch.services.catalogue_service import CatalogueService

router = APIRouter(prefix="/products", tags=["v1: products"])

#: Images are read from the source on every request and never stored, so let
#: the browser keep them briefly.
IMAGE_CACHE_CONTROL = "private, max-age=300"


@router.get("", response_model=ProductListResponse, summary="Browse indexed products")
def list_products(
    limit: int = Query(default=24, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    tenant_id: str = Depends(get_tenant_id),
    service: CatalogueService = Depends(get_catalogue_service),
) -> ProductListResponse:
    products, total, first_images = service.list_products(
        tenant_id, limit=limit, offset=offset
    )
    return ProductListResponse(
        products=[
            ProductListItem(
                **product_summary(product).model_dump(),
                image_url=(
                    service.image_url(first_images[product.id])
                    if first_images.get(product.id) is not None
                    else None
                ),
            )
            for product in products
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{product_id}", response_model=ProductResponse, summary="Get a product")
def get_product(
    product_id: str,
    tenant_id: str = Depends(get_tenant_id),
    service: CatalogueService = Depends(get_catalogue_service),
) -> ProductResponse:
    product, images = service.get_product(tenant_id, product_id)
    return product_response(product, images, service)


@router.get(
    "/{product_id}/images/{image_id}",
    summary="Get a product image from its source",
    response_class=Response,
    responses={
        200: {"content": {"image/*": {}}, "description": "The image bytes"},
        307: {"description": "The image is hosted at its own URL"},
    },
)
def get_product_image(
    product_id: str,
    image_id: str,
    tenant_id: str = Depends(get_tenant_id),
    service: CatalogueService = Depends(get_catalogue_service),
) -> Response:
    content = service.open_product_image(tenant_id, product_id, image_id)
    if content.redirect_url is not None:
        return RedirectResponse(content.redirect_url, status_code=307)
    return Response(
        content=content.data,
        media_type=content.media_type,
        headers={
            "Cache-Control": IMAGE_CACHE_CONTROL,
            "X-Content-Type-Options": "nosniff",
        },
    )
