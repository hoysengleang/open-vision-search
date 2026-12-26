from typing import Optional

from fastapi import APIRouter, Body, Depends, File, Form, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from openvisionsearch.api.form_parsing import (
    parse_crop_form_fields,
    read_upload_within_limit,
)
from openvisionsearch.api.routes.v1._responses import search_response
from openvisionsearch.api.tenant_auth import get_tenant_id
from openvisionsearch.core.config import Settings, get_settings
from openvisionsearch.dependencies import get_product_search_service
from openvisionsearch.schemas.v1 import (
    LIMIT_DESCRIPTION,
    FeedbackRequest,
    FeedbackResponse,
    ProductSearchResponse,
    SimilarProductsRequest,
)
from openvisionsearch.services.product_search_service import (
    ProductFilters,
    ProductSearchService,
)

router = APIRouter(prefix="/search", tags=["v1: search"])


@router.post(
    "/image",
    response_model=ProductSearchResponse,
    summary="Find products that look like a photo",
)
async def search_by_image(
    image: UploadFile = File(..., description="The shopper's photo. Never stored."),
    limit: Optional[int] = Form(default=None, ge=1, description=LIMIT_DESCRIPTION),
    category: Optional[str] = Form(default=None),
    brand: Optional[str] = Form(default=None),
    in_stock: Optional[bool] = Form(default=None),
    min_price: Optional[float] = Form(default=None, ge=0),
    max_price: Optional[float] = Form(default=None, ge=0),
    # A multipart form cannot carry a nested object, so the crop is four
    # numbers, each a fraction of the image's width or height.
    crop_x: Optional[float] = Form(default=None),
    crop_y: Optional[float] = Form(default=None),
    crop_width: Optional[float] = Form(default=None),
    crop_height: Optional[float] = Form(default=None),
    tenant_id: str = Depends(get_tenant_id),
    service: ProductSearchService = Depends(get_product_search_service),
    settings: Settings = Depends(get_settings),
) -> ProductSearchResponse:
    image_bytes = await read_upload_within_limit(
        image, max_bytes=settings.max_image_size_bytes
    )
    # Decoding and inference are slow and synchronous; on the event loop they
    # would stall every other request.
    outcome = await run_in_threadpool(
        service.search_image,
        tenant_id,
        image_bytes=image_bytes,
        limit=limit,
        filters=ProductFilters(
            category=category,
            brand=brand,
            in_stock=in_stock,
            min_price=min_price,
            max_price=max_price,
        ),
        crop=parse_crop_form_fields(
            crop_x=crop_x,
            crop_y=crop_y,
            crop_width=crop_width,
            crop_height=crop_height,
        ),
    )
    return search_response(outcome)


@router.post(
    "/products/{product_id}/similar",
    response_model=ProductSearchResponse,
    summary="Find products that look like an indexed product",
)
def similar_products(
    product_id: str,
    request: Optional[SimilarProductsRequest] = Body(default=None),
    tenant_id: str = Depends(get_tenant_id),
    service: ProductSearchService = Depends(get_product_search_service),
) -> ProductSearchResponse:
    request = request or SimilarProductsRequest()
    outcome = service.similar_products(
        tenant_id,
        product_id,
        limit=request.limit,
        filters=ProductFilters(
            category=request.category,
            brand=request.brand,
            in_stock=request.in_stock,
            min_price=request.min_price,
            max_price=request.max_price,
        ),
    )
    return search_response(outcome)


@router.post(
    "/{search_id}/feedback",
    response_model=FeedbackResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a click or a relevance judgement on a search",
)
def record_feedback(
    search_id: str,
    request: FeedbackRequest,
    tenant_id: str = Depends(get_tenant_id),
    service: ProductSearchService = Depends(get_product_search_service),
) -> FeedbackResponse:
    feedback = service.record_feedback(
        tenant_id,
        search_id,
        event=request.event,
        product_id=request.product_id,
        position=request.position,
    )
    return FeedbackResponse(
        id=feedback.id,
        search_id=feedback.search_id,
        event=feedback.event,
        product_id=feedback.product_id,
        position=feedback.position,
        created_at=feedback.created_at,
    )
