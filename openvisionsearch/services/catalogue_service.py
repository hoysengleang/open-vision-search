"""Tenants, sources, sync jobs, and product lookup for the /v1 API.

Every method that reads catalogue data takes the tenant from the caller's API
key and passes it into a tenant-scoped repository; an id belonging to another
tenant is indistinguishable from one that does not exist.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any, Optional

from PIL import Image

from openvisionsearch.auth import generate_api_key, hash_api_key
from openvisionsearch.connectors import ConnectorFactory
from openvisionsearch.core.config import MIN_API_KEY_LENGTH
from openvisionsearch.core.errors import (
    BadRequestError,
    ConflictError,
    ResourceNotFoundError,
)
from openvisionsearch.db.database import Database
from openvisionsearch.db.repositories import (
    ApiKeyRepository,
    JobRepository,
    ProductImageRepository,
    ProductRepository,
    SourceRepository,
    TenantRepository,
)
from openvisionsearch.models import (
    ApiKey,
    Job,
    JobType,
    Product,
    ProductImage,
    Source,
    Tenant,
)
from openvisionsearch.services.catalogue_sync_service import CatalogueSyncService
from openvisionsearch.services.image_loader import ImageLoader
from openvisionsearch.services.job_runner import JobRunner
from openvisionsearch.utils.ids import random_id


@dataclass(frozen=True)
class ProductImageContent:
    """Either the bytes to serve, or where the merchant already hosts them."""

    data: Optional[bytes] = None
    media_type: Optional[str] = None
    redirect_url: Optional[str] = None


class CatalogueService:
    def __init__(
        self,
        *,
        database: Database,
        connector_factory: ConnectorFactory,
        image_loader: ImageLoader,
        sync_service: CatalogueSyncService,
        job_runner: JobRunner,
        api_prefix: str = "",
    ) -> None:
        self.database = database
        self.connector_factory = connector_factory
        self.image_loader = image_loader
        self.sync_service = sync_service
        self.job_runner = job_runner
        self.api_prefix = api_prefix.rstrip("/")

    # Tenants -----------------------------------------------------------------

    def create_tenant(
        self, *, name: str, api_key: Optional[str] = None
    ) -> tuple[Tenant, str]:
        """Create a tenant and its first key, generated unless one is given.

        The plaintext is returned once and never stored.
        """
        tenant = Tenant(id=random_id("ten"), name=name)
        plaintext = generate_api_key() if api_key is None else api_key.strip()
        if len(plaintext) < MIN_API_KEY_LENGTH:
            raise BadRequestError(
                message=f"An API key needs at least {MIN_API_KEY_LENGTH} characters",
                code="API_KEY_TOO_SHORT",
            )
        key_hash = hash_api_key(plaintext)
        with self.database.write() as connection:
            keys = ApiKeyRepository(connection)
            if keys.get_by_hash(key_hash) is not None:
                raise ConflictError(
                    message="This API key is already in use; choose another",
                    code="API_KEY_TAKEN",
                )
            TenantRepository(connection).create(tenant)
            keys.create(
                ApiKey(
                    id=random_id("key"),
                    tenant_id=tenant.id,
                    name="default",
                    key_hash=key_hash,
                )
            )
        return tenant, plaintext

    # Sources -----------------------------------------------------------------

    def create_source(
        self,
        tenant_id: str,
        *,
        source_type: str,
        name: str,
        config: dict[str, Any],
        source_id: Optional[str] = None,
    ) -> Source:
        source = Source(
            id=source_id or random_id("src"),
            tenant_id=tenant_id,
            type=source_type,
            name=name,
            config=self.connector_factory.normalize_config(source_type, config),
        )
        try:
            with self.database.write() as connection:
                SourceRepository(connection, tenant_id=tenant_id).create(source)
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                message=f"A source named {name!r} already exists",
                code="SOURCE_NAME_TAKEN",
                details={"name": name},
            ) from exc
        return source

    def list_sources(self, tenant_id: str) -> list[Source]:
        with self.database.session() as connection:
            return SourceRepository(connection, tenant_id=tenant_id).list()

    def get_source(self, tenant_id: str, source_id: str) -> Source:
        with self.database.session() as connection:
            source = SourceRepository(connection, tenant_id=tenant_id).get(source_id)
        if source is None:
            raise ResourceNotFoundError(
                message="Source not found",
                code="SOURCE_NOT_FOUND",
                details={"source_id": source_id},
            )
        return source

    def latest_job(self, tenant_id: str, source_id: str) -> Optional[Job]:
        with self.database.session() as connection:
            return JobRepository(connection, tenant_id=tenant_id).latest_for_source(
                source_id
            )

    # Sync jobs ---------------------------------------------------------------

    def request_sync(self, tenant_id: str, source_id: str) -> Job:
        """Queue a sync. At most one runs per source at a time."""
        self.get_source(tenant_id, source_id)
        job = Job(
            id=random_id("job"),
            tenant_id=tenant_id,
            type=JobType.SYNC_SOURCE,
            source_id=source_id,
        )
        with self.database.write() as connection:
            jobs = JobRepository(connection, tenant_id=tenant_id)
            running = jobs.unfinished_for_source(source_id)
            if running is not None:
                raise ConflictError(
                    message="A sync is already queued or running for this source",
                    code="SYNC_ALREADY_RUNNING",
                    details={"job_id": running.id},
                )
            jobs.create(job)

        self.job_runner.submit(
            lambda: self.sync_service.run(tenant_id=tenant_id, job_id=job.id)
        )
        return self.get_job(tenant_id, job.id)

    def get_job(self, tenant_id: str, job_id: str) -> Job:
        with self.database.session() as connection:
            job = JobRepository(connection, tenant_id=tenant_id).get(job_id)
        if job is None:
            raise ResourceNotFoundError(
                message="Job not found",
                code="JOB_NOT_FOUND",
                details={"job_id": job_id},
            )
        return job

    # Products ----------------------------------------------------------------

    def get_product(self, tenant_id: str, product_id: str) -> tuple[Product, list]:
        with self.database.session() as connection:
            product = ProductRepository(connection, tenant_id=tenant_id).get(product_id)
            images = ProductImageRepository(
                connection, tenant_id=tenant_id
            ).list_for_product(product_id)
        if product is None or product.is_deleted:
            raise ResourceNotFoundError(
                message="Product not found",
                code="PRODUCT_NOT_FOUND",
                details={"product_id": product_id},
            )
        return product, images

    def list_products(
        self,
        tenant_id: str,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[Product], int, dict[str, Optional[ProductImage]]]:
        """A page of live products, their total, and each one's first image."""
        with self.database.session() as connection:
            products = ProductRepository(connection, tenant_id=tenant_id)
            page = products.list_page(limit=limit, offset=offset)
            total = products.count()
            images = ProductImageRepository(connection, tenant_id=tenant_id)
            first_images = {
                product.id: next(iter(images.list_for_product(product.id)), None)
                for product in page
            }
        return page, total, first_images

    def image_url(self, image: ProductImage) -> str:
        """Where a client can fetch an image: the merchant's URL, or ours."""
        if image.source_uri.startswith(("http://", "https://")):
            return image.source_uri
        return f"{self.api_prefix}/v1/products/{image.product_id}/images/{image.id}"

    def open_product_image(
        self,
        tenant_id: str,
        product_id: str,
        image_id: str,
    ) -> ProductImageContent:
        """Read an image from its source on demand. Nothing is stored or cached."""
        product, images = self.get_product(tenant_id, product_id)
        image = next((image for image in images if image.id == image_id), None)
        if image is None:
            raise ResourceNotFoundError(
                message="Image not found",
                code="IMAGE_NOT_FOUND",
                details={"product_id": product_id, "image_id": image_id},
            )

        connector = self.connector_factory.build(
            self.get_source(tenant_id, product.source_id)
        )
        public_url = connector.public_image_url(image.source_uri)
        if public_url is not None:
            return ProductImageContent(redirect_url=public_url)

        raw = connector.open_image(image.source_uri)
        # Decoded only to prove the bytes are the image they claim to be.
        decoded = self.image_loader.decode(raw)
        decoded.image.close()
        return ProductImageContent(
            data=raw.data,
            media_type=Image.MIME.get(decoded.format, "application/octet-stream"),
        )
