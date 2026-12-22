"""Synchronise one catalogue source into products, images, and vectors.

Correctness rules, from the specification:

- Writes are idempotent on ``tenant + source + external id``; replaying a sync
  changes nothing.
- Unchanged products and images are skipped by content hash. Image hashes come
  from the bytes actually read, so a file replaced in place is still caught.
- A product's rows and vectors are written in one transaction, so a failure
  part-way leaves the previous searchable state of that product intact.
- Deletions apply only when the source listed every product and every record
  could be identified; otherwise a malformed line could delete a live product.
- Nothing fails silently: every skipped or failed record is in the job report.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from PIL import Image

from openvisionsearch.connectors import (
    ChangeOperation,
    Connector,
    ConnectorFactory,
    RecordError,
    SourceProduct,
)
from openvisionsearch.core.errors import OpenVisionSearchError, SyncFailedError
from openvisionsearch.db.database import Database
from openvisionsearch.db.repositories import (
    JobRepository,
    ProductImageRepository,
    ProductRepository,
    SourceRepository,
    TextVectorRepository,
    VectorRepository,
)
from openvisionsearch.embedding.manager import EmbeddingManager
from openvisionsearch.models import (
    EmbeddingStatus,
    JobStatus,
    Product,
    ProductImage,
    Source,
    SourceStatus,
    VectorRecord,
)
from openvisionsearch.ranking.text_match import prompt_hash, title_prompt
from openvisionsearch.search_engines.base import SearchEngine
from openvisionsearch.services.image_loader import ImageLoader
from openvisionsearch.utils.ids import stable_id

logger = logging.getLogger(__name__)

#: Errors kept in a job report. The counts stay exact past this.
MAX_REPORTED_ERRORS = 100
#: Products processed between progress writes.
PROGRESS_EVERY = 10


@dataclass
class SyncReport:
    """Counts a merchant can act on, stored as the job's progress."""

    products_seen: int = 0
    products_created: int = 0
    products_updated: int = 0
    products_unchanged: int = 0
    products_failed: int = 0
    products_deleted: int = 0
    images_embedded: int = 0
    images_unchanged: int = 0
    images_failed: int = 0
    images_removed: int = 0
    titles_embedded: int = 0
    deletions_skipped: Optional[str] = None
    errors: list[dict[str, Any]] = field(default_factory=list)
    errors_total: int = 0

    def add_error(
        self,
        *,
        message: str,
        external_id: Optional[str] = None,
        image: Optional[str] = None,
        reference: Optional[str] = None,
    ) -> None:
        self.errors_total += 1
        if len(self.errors) >= MAX_REPORTED_ERRORS:
            return
        entry = {"message": message}
        if external_id is not None:
            entry["external_id"] = external_id
        if image is not None:
            entry["image"] = image
        if reference is not None:
            entry["reference"] = reference
        self.errors.append(entry)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class _ImageOutcome:
    image_id: str
    source_uri: str
    position: int
    status: EmbeddingStatus
    content_hash: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    media_type: Optional[str] = None
    error: Optional[str] = None
    image: Optional[Image.Image] = None
    vector: Optional[list] = None
    #: Already embedded for the current model and unchanged.
    reused: bool = False
    moved: bool = False


class CatalogueSyncService:
    def __init__(
        self,
        *,
        database: Database,
        search_engine: SearchEngine,
        embedding_manager: EmbeddingManager,
        connector_factory: ConnectorFactory,
        image_loader: ImageLoader,
    ) -> None:
        self.database = database
        self.search_engine = search_engine
        self.embedding_manager = embedding_manager
        self.connector_factory = connector_factory
        self.image_loader = image_loader

    def run(self, *, tenant_id: str, job_id: str) -> SyncReport:
        """Run one queued sync job to completion.

        Never raises: it runs on a worker thread, where an exception would
        vanish, so every failure is recorded on the job instead.
        """
        report = SyncReport()
        with self.database.write() as connection:
            jobs = JobRepository(connection, tenant_id=tenant_id)
            job = jobs.get(job_id)
            if job is None or job.source_id is None:
                logger.error("Sync job not found", extra={"job_id": job_id})
                return report
            source = SourceRepository(connection, tenant_id=tenant_id).get(job.source_id)
            jobs.mark_running(job_id)
            if source is not None:
                SourceRepository(connection, tenant_id=tenant_id).update_sync_state(
                    source.id,
                    status=SourceStatus.SYNCING,
                    sync_cursor=source.sync_cursor,
                    last_synced_at=source.last_synced_at,
                )

        try:
            if source is None:
                raise SyncFailedError(message="The source of this job no longer exists")
            cursor = self._sync(source, job_id=job_id, report=report)
        except Exception as exc:  # noqa: BLE001 - every failure must reach the job
            if isinstance(exc, OpenVisionSearchError):
                error = exc.message
            else:
                logger.exception("Catalogue sync failed", extra={"job_id": job_id})
                error = f"Unexpected error: {type(exc).__name__}"
            self._finish(
                tenant_id,
                job_id,
                source,
                report,
                status=JobStatus.FAILED,
                error=error,
            )
            return report

        self._finish(
            tenant_id,
            job_id,
            source,
            report,
            status=JobStatus.SUCCEEDED,
            cursor=cursor,
        )
        return report

    def _sync(self, source: Source, *, job_id: str, report: SyncReport) -> Optional[str]:
        connector = self.connector_factory.build(source)
        validation = connector.validate()
        if not validation.ok:
            raise SyncFailedError(message=validation.message, details=validation.details)

        model_version = self.embedding_manager.default_model_version()
        seen: set[str] = set()
        failed_ids: set[str] = set()
        unidentified_errors = 0
        complete_snapshot = True
        cursor: Optional[str] = None

        while True:
            page = connector.iter_changes(cursor)
            complete_snapshot = complete_snapshot and page.complete_snapshot
            for record_error in page.errors:
                unidentified_errors += self._record_error(
                    record_error, report, failed_ids
                )

            for change in page.changes:
                if change.operation is ChangeOperation.DELETE:
                    if self._delete_product(source, change.external_id):
                        report.products_deleted += 1
                    continue

                seen.add(change.external_id)
                if not self._try_sync_product(
                    source,
                    connector,
                    change.product,
                    model_version=model_version,
                    job_id=job_id,
                    report=report,
                ):
                    failed_ids.add(change.external_id)

            cursor = page.next_cursor
            if not page.has_more:
                break

        if not complete_snapshot:
            report.deletions_skipped = "The source sent changes, not a full listing"
        else:
            self._delete_missing(
                source,
                keep=seen | failed_ids,
                unidentified_errors=unidentified_errors,
                report=report,
            )

        return connector.checkpoint() or cursor

    def _try_sync_product(
        self,
        source: Source,
        connector: Connector,
        source_product: SourceProduct,
        *,
        model_version: str,
        job_id: str,
        report: SyncReport,
    ) -> bool:
        """Sync one product, recording any failure instead of raising it."""
        report.products_seen += 1
        try:
            self._sync_product(
                source,
                connector,
                source_product,
                model_version=model_version,
                report=report,
            )
        except Exception as exc:  # noqa: BLE001 - one product must not stop the run
            report.products_failed += 1
            report.add_error(
                message=_describe(exc), external_id=source_product.external_id
            )
            if not isinstance(exc, OpenVisionSearchError):
                logger.exception(
                    "Product sync failed",
                    extra={"job_id": job_id, "external_id": source_product.external_id},
                )
            return False
        finally:
            if report.products_seen % PROGRESS_EVERY == 0:
                self._save_progress(source.tenant_id, job_id, report)
        return True

    def _sync_product(
        self,
        source: Source,
        connector: Connector,
        source_product: SourceProduct,
        *,
        model_version: str,
        report: SyncReport,
    ) -> None:
        tenant_id = source.tenant_id
        content_hash = source_product.content_hash()

        with self.database.session() as connection:
            existing = ProductRepository(
                connection, tenant_id=tenant_id
            ).get_by_external_id(source.id, source_product.external_id)
            product_id = (
                existing.id
                if existing is not None
                else stable_id("prod", source.id, source_product.external_id)
            )
            existing_images = {
                image.source_uri: image
                for image in ProductImageRepository(
                    connection, tenant_id=tenant_id
                ).list_for_product(product_id)
            }
            embedded_image_ids = VectorRepository(
                connection, tenant_id=tenant_id
            ).image_ids_for_model(product_id, model_version)
            stored_text_hash = TextVectorRepository(
                connection, tenant_id=tenant_id
            ).text_hash(product_id, model_version)

        outcomes = [
            self._read_image(
                connector,
                product_id=product_id,
                image_ref=image_ref,
                position=position,
                prior=existing_images.get(image_ref),
                embedded_image_ids=embedded_image_ids,
                model_version=model_version,
            )
            for position, image_ref in enumerate(source_product.images)
        ]
        self._embed_pending(outcomes)
        text_vector, text_hash = self._embed_title(
            source_product, stored_text_hash, report=report
        )

        removed = [
            image
            for source_uri, image in existing_images.items()
            if source_uri not in source_product.images
        ]
        unchanged = (
            existing is not None
            and not existing.is_deleted
            and existing.content_hash == content_hash
            and not removed
            and all(outcome.reused and not outcome.moved for outcome in outcomes)
            and text_vector is None
        )

        for outcome in outcomes:
            if outcome.status is EmbeddingStatus.FAILED:
                report.images_failed += 1
                report.add_error(
                    message=outcome.error or "Image failed",
                    external_id=source_product.external_id,
                    image=outcome.source_uri,
                )
            elif outcome.reused:
                report.images_unchanged += 1
            else:
                report.images_embedded += 1

        if unchanged:
            report.products_unchanged += 1
            return

        self._write_product(
            source,
            source_product,
            product_id=product_id,
            content_hash=content_hash,
            created_at=existing.created_at if existing is not None else None,
            outcomes=outcomes,
            removed=removed,
            model_version=model_version,
            text_vector=text_vector,
            text_hash=text_hash,
        )
        report.images_removed += len(removed)
        if existing is None or existing.is_deleted:
            report.products_created += 1
        else:
            report.products_updated += 1

    def _read_image(
        self,
        connector: Connector,
        *,
        product_id: str,
        image_ref: str,
        position: int,
        prior: Optional[ProductImage],
        embedded_image_ids: set,
        model_version: str,
    ) -> _ImageOutcome:
        outcome = _ImageOutcome(
            image_id=prior.id
            if prior is not None
            else stable_id("img", product_id, image_ref),
            source_uri=image_ref,
            position=position,
            status=EmbeddingStatus.PENDING,
        )
        try:
            raw = connector.open_image(image_ref)
            outcome.content_hash = "sha256:" + hashlib.sha256(raw.data).hexdigest()

            if (
                prior is not None
                and prior.content_hash == outcome.content_hash
                and prior.embedding_status is EmbeddingStatus.READY
                and prior.model_version == model_version
                and prior.id in embedded_image_ids
            ):
                outcome.status = EmbeddingStatus.READY
                outcome.width, outcome.height = prior.width, prior.height
                outcome.media_type = prior.media_type
                outcome.reused = True
                outcome.moved = prior.position != position
                return outcome

            decoded = self.image_loader.decode(raw)
        except Exception as exc:  # noqa: BLE001 - reported per image
            outcome.status = EmbeddingStatus.FAILED
            outcome.error = _describe(exc)
            return outcome

        outcome.width, outcome.height = decoded.width, decoded.height
        outcome.media_type = Image.MIME.get(decoded.format)
        outcome.image = decoded.image
        return outcome

    def _embed_pending(self, outcomes: list[_ImageOutcome]) -> None:
        pending = [
            outcome
            for outcome in outcomes
            if outcome.status is EmbeddingStatus.PENDING and outcome.image is not None
        ]
        if not pending:
            return

        images = [outcome.image for outcome in pending]
        try:
            vectors = self.embedding_manager.get_default_provider().embed_images(images)
        except Exception as exc:  # noqa: BLE001 - reported per image
            for outcome in pending:
                outcome.status = EmbeddingStatus.FAILED
                outcome.error = f"Embedding failed: {_describe(exc)}"
            return
        finally:
            for outcome in pending:
                outcome.image.close()
                outcome.image = None

        if len(vectors) != len(pending):
            for outcome in pending:
                outcome.status = EmbeddingStatus.FAILED
                outcome.error = (
                    f"Embedding failed: the model returned {len(vectors)} vectors "
                    f"for {len(pending)} images"
                )
            return

        for outcome, vector in zip(pending, vectors):
            outcome.status = EmbeddingStatus.READY
            outcome.vector = [float(value) for value in vector]

    def _embed_title(
        self,
        source_product: SourceProduct,
        stored_hash: Optional[str],
        *,
        report: SyncReport,
    ) -> tuple[Optional[list], Optional[str]]:
        """Embed the title prompt if it changed.

        Returns ``(vector, hash)``: a vector to store, or ``(None, hash)`` when
        the stored one is current, or ``(None, None)`` when there is nothing to
        store and any old vector must go. A failure only costs the bonus, so it
        is reported, not raised; the next sync tries again.
        """
        provider = self.embedding_manager.get_default_provider()
        prompt = title_prompt(source_product.title)
        if prompt is None or not provider.supports_text:
            return None, None
        text_hash = prompt_hash(prompt)
        if text_hash == stored_hash:
            return None, text_hash
        try:
            vector = [float(value) for value in provider.embed_text(prompt)]
        except Exception as exc:  # noqa: BLE001 - reported, and search still works
            report.add_error(
                message=f"Title embedding failed: {_describe(exc)}",
                external_id=source_product.external_id,
            )
            # The stored vector describes the previous title.
            return None, None
        report.titles_embedded += 1
        return vector, text_hash

    def _write_product(
        self,
        source: Source,
        source_product: SourceProduct,
        *,
        product_id: str,
        content_hash: str,
        created_at: Optional[datetime],
        outcomes: list[_ImageOutcome],
        removed: list[ProductImage],
        model_version: str,
        text_vector: Optional[list],
        text_hash: Optional[str],
    ) -> None:
        tenant_id = source.tenant_id
        now = datetime.now(timezone.utc)

        with self.database.write() as connection:
            ProductRepository(connection, tenant_id=tenant_id).upsert(
                Product(
                    id=product_id,
                    tenant_id=tenant_id,
                    source_id=source.id,
                    external_id=source_product.external_id,
                    content_hash=content_hash,
                    title=source_product.title,
                    description=source_product.description,
                    category=source_product.category,
                    brand=source_product.brand,
                    price=source_product.price,
                    currency=source_product.currency,
                    in_stock=source_product.in_stock,
                    attributes=source_product.attributes,
                    source_url=source_product.source_url,
                    deleted_at=None,
                    created_at=created_at or now,
                    updated_at=now,
                )
            )

            images = ProductImageRepository(connection, tenant_id=tenant_id)
            vectors = VectorRepository(connection, tenant_id=tenant_id)
            for image in removed:
                self.search_engine.delete(tenant_id, vectors.ids_for_image(image.id))
                images.delete(image.id)

            new_records = []
            for outcome in outcomes:
                if not outcome.reused:
                    # Replaced or failed: its old vector no longer describes it.
                    self.search_engine.delete(
                        tenant_id, vectors.ids_for_image(outcome.image_id)
                    )
                images.upsert(
                    ProductImage(
                        id=outcome.image_id,
                        tenant_id=tenant_id,
                        product_id=product_id,
                        source_uri=outcome.source_uri,
                        position=outcome.position,
                        content_hash=outcome.content_hash,
                        width=outcome.width,
                        height=outcome.height,
                        media_type=outcome.media_type,
                        embedding_status=outcome.status,
                        model_version=(
                            model_version
                            if outcome.status is EmbeddingStatus.READY
                            else None
                        ),
                        error=outcome.error,
                        created_at=now,
                        updated_at=now,
                    )
                )
                if outcome.status is EmbeddingStatus.READY and not outcome.reused:
                    new_records.append(
                        VectorRecord(
                            id=stable_id("vec", outcome.image_id, model_version),
                            tenant_id=tenant_id,
                            product_id=product_id,
                            image_id=outcome.image_id,
                            model_version=model_version,
                            dimension=len(outcome.vector),
                            vector=outcome.vector,
                        )
                    )

            self.search_engine.upsert(new_records)

            text_vectors = TextVectorRepository(connection, tenant_id=tenant_id)
            if text_vector is not None:
                text_vectors.upsert(
                    product_id,
                    model_version=model_version,
                    vector=text_vector,
                    text_hash=text_hash,
                )
            elif text_hash is None:
                # No title, or no vector for it: a stale one must not keep scoring.
                text_vectors.delete(product_id)

    def _delete_missing(
        self,
        source: Source,
        *,
        keep: set,
        unidentified_errors: int,
        report: SyncReport,
    ) -> None:
        """Delete what a full listing left out, unless the listing was damaged."""
        if unidentified_errors:
            report.deletions_skipped = (
                f"{unidentified_errors} record(s) could not be identified, so no "
                "product was deleted on this run; fix them and sync again"
            )
            return

        with self.database.session() as connection:
            live = ProductRepository(
                connection, tenant_id=source.tenant_id
            ).live_ids_for_source(source.id)

        for external_id in sorted(set(live) - keep):
            if self._delete_product(source, external_id):
                report.products_deleted += 1

    def _delete_product(self, source: Source, external_id: str) -> bool:
        """Remove a product from search, keeping a tombstone for analytics."""
        tenant_id = source.tenant_id
        with self.database.write() as connection:
            products = ProductRepository(connection, tenant_id=tenant_id)
            product = products.get_by_external_id(source.id, external_id)
            if product is None or product.is_deleted:
                return False
            self.search_engine.delete_for_product(tenant_id, product.id)
            ProductImageRepository(connection, tenant_id=tenant_id).delete_for_product(
                product.id
            )
            products.mark_deleted(product.id)
        return True

    def _record_error(
        self,
        record_error: RecordError,
        report: SyncReport,
        failed_ids: set,
    ) -> int:
        report.add_error(
            message=record_error.message,
            external_id=record_error.external_id,
            reference=record_error.reference,
        )
        if record_error.external_id is None:
            return 1
        failed_ids.add(record_error.external_id)
        report.products_failed += 1
        return 0

    def _save_progress(self, tenant_id: str, job_id: str, report: SyncReport) -> None:
        with self.database.write() as connection:
            JobRepository(connection, tenant_id=tenant_id).update_progress(
                job_id, report.to_dict()
            )

    def _finish(
        self,
        tenant_id: str,
        job_id: str,
        source: Optional[Source],
        report: SyncReport,
        *,
        status: JobStatus,
        error: Optional[str] = None,
        cursor: Optional[str] = None,
    ) -> None:
        with self.database.write() as connection:
            JobRepository(connection, tenant_id=tenant_id).finish(
                job_id,
                status=status,
                progress=report.to_dict(),
                error=error,
            )
            if source is None:
                return
            sources = SourceRepository(connection, tenant_id=tenant_id)
            if status is JobStatus.SUCCEEDED:
                sources.update_sync_state(
                    source.id,
                    status=SourceStatus.READY,
                    sync_cursor=cursor,
                    last_synced_at=datetime.now(timezone.utc),
                )
            else:
                sources.update_sync_state(
                    source.id,
                    status=SourceStatus.ERROR,
                    sync_cursor=source.sync_cursor,
                    last_synced_at=source.last_synced_at,
                )


def _describe(exc: Exception) -> str:
    if isinstance(exc, OpenVisionSearchError):
        return f"{exc.code}: {exc.message}"
    return f"{type(exc).__name__}: {exc}"
