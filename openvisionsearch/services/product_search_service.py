"""Image-to-product and product-to-product search.

The engine returns image-level hits; this service groups them into products,
applies the product filters, and records a privacy-conscious search event. The
shopper's query image is decoded, embedded, and dropped: it is never stored.
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np

from openvisionsearch.core.config import Settings
from openvisionsearch.core.errors import (
    BadRequestError,
    ConflictError,
    ResourceNotFoundError,
)
from openvisionsearch.db.database import Database
from openvisionsearch.db.repositories import (
    FeedbackEventRepository,
    ProductImageRepository,
    ProductRepository,
    SearchEventRepository,
    TextVectorRepository,
    VectorRepository,
)
from openvisionsearch.embedding.manager import EmbeddingManager
from openvisionsearch.models import (
    FeedbackEvent,
    FeedbackEventType,
    Product,
    ProductImage,
    SearchEvent,
)
from openvisionsearch.ranking import ProductMatch, group_by_product
from openvisionsearch.schemas.image import CropRectangle
from openvisionsearch.search_engines.base import (
    SearchEngine,
    VectorHit,
    VectorSearchRequest,
)
from openvisionsearch.search_engines.native import SCORE_DECIMALS
from openvisionsearch.services.catalogue_service import CatalogueService
from openvisionsearch.services.image_loader import ImageLoader, RawImage
from openvisionsearch.utils.ids import random_id
from openvisionsearch.utils.image_utils import crop_to_normalized_box

#: Exact search is cheap, so widen the candidate pool until enough distinct
#: products appear, up to this many image hits.
MAX_CANDIDATES = 2_000
#: A product's own images used as queries for "similar products".
MAX_SIMILAR_QUERY_IMAGES = 8


@dataclass(frozen=True)
class ProductFilters:
    """Strict filters. A product that fails one is excluded, not down-ranked."""

    category: Optional[str] = None
    brand: Optional[str] = None
    in_stock: Optional[bool] = None
    min_price: Optional[float] = None
    max_price: Optional[float] = None

    def __post_init__(self) -> None:
        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise BadRequestError(
                message="min_price must not be greater than max_price",
                code="INVALID_PRICE_RANGE",
                details={"min_price": self.min_price, "max_price": self.max_price},
            )

    def to_engine_filters(self) -> dict[str, Any]:
        filters: dict[str, Any] = {}
        for name in ("category", "brand", "in_stock"):
            value = getattr(self, name)
            if value is not None:
                filters[name] = value
        price: dict[str, float] = {}
        if self.min_price is not None:
            price["gte"] = self.min_price
        if self.max_price is not None:
            price["lte"] = self.max_price
        if price:
            filters["price"] = price
        return filters

    def to_record(self) -> dict[str, Any]:
        return {name: value for name, value in self.__dict__.items() if value is not None}


@dataclass(frozen=True)
class ProductResult:
    product: Product
    image: ProductImage
    image_url: str
    #: What the results are ordered by: visual score plus the title bonus.
    score: float
    #: Cosine similarity of the best-matching image alone.
    visual_score: float


@dataclass(frozen=True)
class _Ranked:
    match: ProductMatch
    score: float


@dataclass(frozen=True)
class ProductSearchOutcome:
    search_id: str
    took_ms: int
    model_version: str
    results: list[ProductResult] = field(default_factory=list)


class ProductSearchService:
    def __init__(
        self,
        *,
        settings: Settings,
        database: Database,
        search_engine: SearchEngine,
        embedding_manager: EmbeddingManager,
        image_loader: ImageLoader,
        catalogue_service: CatalogueService,
    ) -> None:
        self.settings = settings
        self.database = database
        self.search_engine = search_engine
        self.embedding_manager = embedding_manager
        self.image_loader = image_loader
        self.catalogue_service = catalogue_service

    def search_image(
        self,
        tenant_id: str,
        *,
        image_bytes: bytes,
        limit: Optional[int],
        filters: ProductFilters,
        crop: Optional[CropRectangle] = None,
    ) -> ProductSearchOutcome:
        started = time.perf_counter()
        resolved_limit = self._resolve_limit(limit)

        # The upload's filename is ignored: phones and chat apps mislabel files
        # all the time, and the real format is read from the bytes anyway.
        decoded = self.image_loader.decode(RawImage(data=image_bytes))
        try:
            image = (
                crop_to_normalized_box(decoded.image, **crop.model_dump())
                if crop is not None
                else decoded.image
            )
            try:
                vector = self.embedding_manager.get_default_provider().embed_image(image)
            finally:
                if image is not decoded.image:
                    image.close()
        finally:
            decoded.image.close()

        model_version = self.embedding_manager.default_model_version()
        matches = self._search(
            tenant_id,
            vectors=[vector],
            model_version=model_version,
            limit=self._shortlist_size(resolved_limit),
            filters=filters,
        )
        ranked = self._rerank(
            tenant_id,
            matches,
            query_vector=vector,
            model_version=model_version,
            limit=resolved_limit,
        )
        return self._outcome(
            tenant_id,
            search_type="image",
            ranked=ranked,
            filters=filters,
            model_version=model_version,
            started=started,
        )

    def similar_products(
        self,
        tenant_id: str,
        product_id: str,
        *,
        limit: Optional[int],
        filters: ProductFilters,
    ) -> ProductSearchOutcome:
        started = time.perf_counter()
        resolved_limit = self._resolve_limit(limit)
        self.catalogue_service.get_product(tenant_id, product_id)

        model_version = self.embedding_manager.default_model_version()
        with self.database.session() as connection:
            records = [
                record
                for record in VectorRepository(
                    connection, tenant_id=tenant_id
                ).list_for_product(product_id)
                if record.model_version == model_version
            ]
        if not records:
            raise ConflictError(
                message=(
                    "This product has no searchable images for the current model; "
                    "sync its source and check the job report for image errors"
                ),
                code="PRODUCT_NOT_INDEXED",
                details={"product_id": product_id, "model_version": model_version},
            )

        matches = self._search(
            tenant_id,
            vectors=[record.vector for record in records[:MAX_SIMILAR_QUERY_IMAGES]],
            model_version=model_version,
            limit=self._shortlist_size(resolved_limit),
            filters=filters,
            exclude_product_ids=(product_id,),
        )
        ranked = self._rerank(
            tenant_id,
            matches,
            query_vector=records[0].vector,
            model_version=model_version,
            limit=resolved_limit,
        )
        return self._outcome(
            tenant_id,
            search_type="similar",
            ranked=ranked,
            filters=filters,
            model_version=model_version,
            started=started,
        )

    def record_feedback(
        self,
        tenant_id: str,
        search_id: str,
        *,
        event: FeedbackEventType,
        product_id: Optional[str],
        position: Optional[int],
    ) -> FeedbackEvent:
        feedback = FeedbackEvent(
            id=random_id("fb"),
            tenant_id=tenant_id,
            search_id=search_id,
            event=event,
            product_id=product_id,
            position=position,
        )
        with self.database.write() as connection:
            if (
                SearchEventRepository(connection, tenant_id=tenant_id).get(search_id)
                is None
            ):
                raise ResourceNotFoundError(
                    message="Search not found",
                    code="SEARCH_NOT_FOUND",
                    details={"search_id": search_id},
                )
            if (
                product_id is not None
                and ProductRepository(connection, tenant_id=tenant_id).get(product_id)
                is None
            ):
                raise ResourceNotFoundError(
                    message="Product not found",
                    code="PRODUCT_NOT_FOUND",
                    details={"product_id": product_id},
                )
            try:
                FeedbackEventRepository(connection, tenant_id=tenant_id).create(feedback)
            except sqlite3.IntegrityError as exc:
                raise ConflictError(message="Could not record feedback") from exc
        return feedback

    def _search(
        self,
        tenant_id: str,
        *,
        vectors: list[list[float]],
        model_version: str,
        limit: int,
        filters: ProductFilters,
        exclude_product_ids: tuple = (),
    ) -> list[ProductMatch]:
        """Widen the candidate pool until ``limit`` distinct products appear.

        A product with many near-identical images can fill a small pool on its
        own, so a fixed multiplier is not enough to guarantee ``limit`` results.
        """
        engine_filters = filters.to_engine_filters()
        candidates = min(
            limit * self.settings.search_candidate_multiplier, MAX_CANDIDATES
        )
        while True:
            hits: list[VectorHit] = []
            exhausted = True
            for vector in vectors:
                found = self.search_engine.search(
                    VectorSearchRequest(
                        tenant_id=tenant_id,
                        model_version=model_version,
                        vector=vector,
                        limit=candidates,
                        filters=engine_filters,
                        exclude_product_ids=exclude_product_ids,
                    )
                )
                hits.extend(found)
                exhausted = exhausted and len(found) < candidates

            matches = group_by_product(hits)
            if len(matches) >= limit or exhausted or candidates >= MAX_CANDIDATES:
                return matches[:limit]
            candidates = min(candidates * 4, MAX_CANDIDATES)

    def _shortlist_size(self, limit: int) -> int:
        """How many visual matches the title bonus may reorder."""
        if self.settings.text_match_weight <= 0:
            return limit
        return min(limit * self.settings.search_candidate_multiplier, MAX_CANDIDATES)

    def _rerank(
        self,
        tenant_id: str,
        matches: list[ProductMatch],
        *,
        query_vector: list,
        model_version: str,
        limit: int,
    ) -> list[_Ranked]:
        """Add the title bonus to the visual shortlist, then cut to ``limit``.

        A product without a stored title vector (no title, or a model without
        a text encoder) keeps its visual score unchanged.
        """
        weight = self.settings.text_match_weight
        if weight <= 0 or not matches:
            return [_Ranked(match=match, score=match.score) for match in matches[:limit]]

        with self.database.session() as connection:
            titles = TextVectorRepository(connection, tenant_id=tenant_id).matrix_for(
                [match.product_id for match in matches], model_version
            )
        if not titles:
            return [_Ranked(match=match, score=match.score) for match in matches[:limit]]

        query = np.asarray(query_vector, dtype=np.float32)
        query = query / np.linalg.norm(query)
        ranked = [
            _Ranked(
                match=match,
                score=match.score
                + (
                    weight * float(titles[match.product_id] @ query)
                    if match.product_id in titles
                    else 0.0
                ),
            )
            for match in matches
        ]
        # Rounded like the engine's ordering, so ties break the same way on
        # every machine.
        ranked.sort(
            key=lambda entry: (
                -round(entry.score, SCORE_DECIMALS),
                entry.match.product_id,
            )
        )
        return ranked[:limit]

    def _outcome(
        self,
        tenant_id: str,
        *,
        search_type: str,
        ranked: list[_Ranked],
        filters: ProductFilters,
        model_version: str,
        started: float,
    ) -> ProductSearchOutcome:
        with self.database.session() as connection:
            products = ProductRepository(connection, tenant_id=tenant_id).get_many(
                [entry.match.product_id for entry in ranked]
            )
            images = ProductImageRepository(connection, tenant_id=tenant_id).get_many(
                [entry.match.image_id for entry in ranked]
            )

        results = [
            ProductResult(
                product=products[entry.match.product_id],
                image=images[entry.match.image_id],
                image_url=self.catalogue_service.image_url(images[entry.match.image_id]),
                score=round(entry.score, 4),
                visual_score=round(entry.match.score, 4),
            )
            for entry in ranked
            if entry.match.product_id in products and entry.match.image_id in images
        ]
        took_ms = round((time.perf_counter() - started) * 1000)

        event = SearchEvent(
            id=random_id("search"),
            tenant_id=tenant_id,
            search_type=search_type,
            filters=filters.to_record(),
            result_count=len(results),
            latency_ms=took_ms,
            engine=self.search_engine.name,
            model_version=model_version,
        )
        with self.database.write() as connection:
            SearchEventRepository(connection, tenant_id=tenant_id).create(event)

        return ProductSearchOutcome(
            search_id=event.id,
            took_ms=took_ms,
            model_version=model_version,
            results=results,
        )

    def _resolve_limit(self, limit: Optional[int]) -> int:
        resolved = limit or self.settings.default_top_k
        if resolved > self.settings.max_top_k:
            raise BadRequestError(
                message="limit exceeds the configured maximum",
                code="LIMIT_TOO_LARGE",
                details={"limit": resolved, "max_limit": self.settings.max_top_k},
            )
        return resolved
