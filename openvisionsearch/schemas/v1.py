"""Request and response models for the /v1 product API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field

from openvisionsearch.models import FeedbackEventType

LIMIT_DESCRIPTION = (
    "Number of products to return. Defaults to DEFAULT_TOP_K and is capped by MAX_TOP_K."
)


class TenantCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200, examples=["Example Shop"])


class TenantCreatedResponse(BaseModel):
    id: str
    name: str
    status: str
    created_at: datetime
    api_key: str = Field(
        ...,
        description="The tenant's API key. Shown once: only its hash is stored.",
    )


class SourceCreateRequest(BaseModel):
    type: str = Field(default="local_manifest", examples=["local_manifest"])
    name: str = Field(..., min_length=1, max_length=200, examples=["Main catalogue"])
    config: dict[str, Any] = Field(
        default_factory=dict,
        examples=[{"path": "catalogue", "manifest": "catalogue.jsonl"}],
    )


class JobResponse(BaseModel):
    id: str
    type: str
    status: str
    source_id: Optional[str] = None
    progress: dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class SourceResponse(BaseModel):
    id: str
    type: str
    name: str
    config: dict[str, Any]
    status: str
    last_synced_at: Optional[datetime] = None
    created_at: datetime
    last_job: Optional[JobResponse] = None


class SourceListResponse(BaseModel):
    sources: list[SourceResponse]


class ProductImageResponse(BaseModel):
    id: str
    url: str
    position: int
    embedding_status: str
    width: Optional[int] = None
    height: Optional[int] = None
    media_type: Optional[str] = None
    error: Optional[str] = None


class ProductSummary(BaseModel):
    id: str
    external_id: str
    title: Optional[str] = None
    category: Optional[str] = None
    brand: Optional[str] = None
    price: Optional[float] = None
    currency: Optional[str] = None
    in_stock: Optional[bool] = None
    source_url: Optional[str] = None


class ProductResponse(ProductSummary):
    source_id: str
    description: Optional[str] = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    images: list[ProductImageResponse]
    updated_at: datetime


class ProductListItem(ProductSummary):
    image_url: Optional[str] = None


class ProductListResponse(BaseModel):
    products: list[ProductListItem]
    total: int
    limit: int
    offset: int


class MatchedImage(BaseModel):
    id: str
    url: str


class ProductSearchResult(BaseModel):
    product: ProductSummary
    matched_image: MatchedImage
    score: float = Field(
        ...,
        description=(
            "What results are ordered by: visual_score plus TEXT_MATCH_WEIGHT times "
            "how well the photo matches the product title. Comparable within one "
            "search, not a percentage or a probability."
        ),
    )
    visual_score: float = Field(
        ...,
        description="Cosine similarity of the best-matching image, between -1 and 1.",
    )


class ProductSearchResponse(BaseModel):
    search_id: str
    took_ms: int
    model_version: str
    results: list[ProductSearchResult]


class SimilarProductsRequest(BaseModel):
    limit: Optional[int] = Field(default=None, ge=1, description=LIMIT_DESCRIPTION)
    category: Optional[str] = None
    brand: Optional[str] = None
    in_stock: Optional[bool] = None
    min_price: Optional[float] = Field(default=None, ge=0)
    max_price: Optional[float] = Field(default=None, ge=0)


class FeedbackRequest(BaseModel):
    event: FeedbackEventType = Field(..., examples=["click"])
    product_id: Optional[str] = Field(default=None, examples=["prod_123"])
    position: Optional[int] = Field(
        default=None,
        ge=1,
        description="1-based rank of the product in the results.",
    )


class FeedbackResponse(BaseModel):
    id: str
    search_id: str
    event: FeedbackEventType
    product_id: Optional[str] = None
    position: Optional[int] = None
    created_at: datetime


class ReadinessResponse(BaseModel):
    status: str
    search_engine: str
    database: str
