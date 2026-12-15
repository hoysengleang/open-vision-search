"""Domain objects to /v1 response models."""

from __future__ import annotations

from typing import Optional

from openvisionsearch.models import Job, Product, ProductImage, Source
from openvisionsearch.schemas.v1 import (
    JobResponse,
    MatchedImage,
    ProductImageResponse,
    ProductResponse,
    ProductSearchResponse,
    ProductSearchResult,
    ProductSummary,
    SourceResponse,
)
from openvisionsearch.services.catalogue_service import CatalogueService
from openvisionsearch.services.product_search_service import ProductSearchOutcome


def job_response(job: Job) -> JobResponse:
    return JobResponse(
        id=job.id,
        type=job.type.value,
        status=job.status.value,
        source_id=job.source_id,
        progress=job.progress,
        error=job.error,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


def source_response(source: Source, last_job: Optional[Job] = None) -> SourceResponse:
    return SourceResponse(
        id=source.id,
        type=source.type,
        name=source.name,
        config=source.config,
        status=source.status.value,
        last_synced_at=source.last_synced_at,
        created_at=source.created_at,
        last_job=job_response(last_job) if last_job is not None else None,
    )


def product_summary(product: Product) -> ProductSummary:
    return ProductSummary(
        id=product.id,
        external_id=product.external_id,
        title=product.title,
        category=product.category,
        brand=product.brand,
        price=product.price,
        currency=product.currency,
        in_stock=product.in_stock,
        source_url=product.source_url,
    )


def product_response(
    product: Product,
    images: list[ProductImage],
    catalogue: CatalogueService,
) -> ProductResponse:
    return ProductResponse(
        **product_summary(product).model_dump(),
        source_id=product.source_id,
        description=product.description,
        attributes=product.attributes,
        updated_at=product.updated_at,
        images=[
            ProductImageResponse(
                id=image.id,
                url=catalogue.image_url(image),
                position=image.position,
                embedding_status=image.embedding_status.value,
                width=image.width,
                height=image.height,
                media_type=image.media_type,
                error=image.error,
            )
            for image in images
        ],
    )


def search_response(outcome: ProductSearchOutcome) -> ProductSearchResponse:
    return ProductSearchResponse(
        search_id=outcome.search_id,
        took_ms=outcome.took_ms,
        model_version=outcome.model_version,
        results=[
            ProductSearchResult(
                product=product_summary(result.product),
                matched_image=MatchedImage(id=result.image.id, url=result.image_url),
                score=result.score,
                visual_score=result.visual_score,
            )
            for result in outcome.results
        ],
    )
