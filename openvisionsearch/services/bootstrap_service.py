"""Startup tasks that make the first run work with no manual setup.

- ``ADMIN_API_KEY`` becomes an administrative key that can create tenants.
- ``DEMO_API_KEY`` creates a "demo" tenant whose source is the bundled example
  catalogue, and queues its first sync, so ``docker compose up`` ends with a
  searchable catalogue. It is refused in production.
- Jobs a previous process left unfinished are failed with a clear message.
- Sources indexed by a different model version (a new model, framing, or view
  count) are queued for a re-sync, because their old vectors are never
  compared with new queries and search would otherwise come back empty.

Keys come from the environment, so only their hashes are written; changing a
value and restarting revokes the previous one.
"""

from __future__ import annotations

import logging
from typing import Optional

from openvisionsearch.auth import hash_api_key
from openvisionsearch.core.config import Settings
from openvisionsearch.db.database import Database
from openvisionsearch.db.repositories import (
    ApiKeyRepository,
    JobRepository,
    SourceRepository,
    TenantRepository,
    VectorRepository,
)
from openvisionsearch.embedding.manager import EmbeddingManager
from openvisionsearch.models import ApiKey, Tenant
from openvisionsearch.services.catalogue_service import CatalogueService
from openvisionsearch.utils.ids import stable_id

logger = logging.getLogger(__name__)

ADMIN_KEY_NAME = "env:ADMIN_API_KEY"
DEMO_KEY_NAME = "env:DEMO_API_KEY"
DEMO_TENANT_ID = "demo"
DEMO_SOURCE_NAME = "Example catalogue"
INTERRUPTED_JOB_ERROR = (
    "The server restarted before this job finished; request the sync again"
)


class BootstrapService:
    def __init__(
        self,
        *,
        settings: Settings,
        database: Database,
        catalogue_service: CatalogueService,
        embedding_manager: EmbeddingManager,
    ) -> None:
        self.settings = settings
        self.database = database
        self.catalogue_service = catalogue_service
        self.embedding_manager = embedding_manager

    def run(self) -> None:
        self.fail_interrupted_jobs()
        if self.settings.admin_api_key:
            self.register_admin_key(self.settings.admin_api_key)
        if self.settings.demo_api_key:
            self.prepare_demo(self.settings.demo_api_key)
        self.resync_outdated_sources()

    def resync_outdated_sources(self) -> list[str]:
        """Queue a sync for every synced source of a tenant with stale vectors."""
        model_version = self.embedding_manager.default_model_version()
        with self.database.session() as connection:
            outdated = [
                (tenant.id, source.id)
                for tenant in TenantRepository(connection).list()
                if VectorRepository(connection, tenant_id=tenant.id).has_other_models(
                    model_version
                )
                for source in SourceRepository(connection, tenant_id=tenant.id).list()
                if source.last_synced_at is not None
                and JobRepository(connection, tenant_id=tenant.id).unfinished_for_source(
                    source.id
                )
                is None
            ]

        jobs = []
        for tenant_id, source_id in outdated:
            job = self.catalogue_service.request_sync(tenant_id, source_id)
            jobs.append(job.id)
        if jobs:
            logger.info(
                "Queued re-syncs for a new model version",
                extra={"model_version": model_version, "jobs": len(jobs)},
            )
        return jobs

    def fail_interrupted_jobs(self) -> int:
        failed = 0
        with self.database.write() as connection:
            for tenant in TenantRepository(connection).list():
                failed += JobRepository(connection, tenant_id=tenant.id).fail_unfinished(
                    error=INTERRUPTED_JOB_ERROR
                )
        if failed:
            logger.warning(
                "Marked interrupted sync jobs as failed", extra={"count": failed}
            )
        return failed

    def register_admin_key(self, plaintext: str) -> None:
        key_hash = hash_api_key(plaintext)
        with self.database.write() as connection:
            ApiKeyRepository(connection).replace_named(
                ApiKey(
                    id=stable_id("key", ADMIN_KEY_NAME),
                    name=ADMIN_KEY_NAME,
                    key_hash=key_hash,
                    is_admin=True,
                )
            )

    def prepare_demo(self, plaintext: str) -> Optional[str]:
        """Create the demo tenant and source if needed; queue a first sync.

        Returns the queued job id, or None when the demo was already synced.
        """
        source_id = stable_id("src", DEMO_TENANT_ID, DEMO_SOURCE_NAME)
        key_hash = hash_api_key(plaintext)
        with self.database.write() as connection:
            tenants = TenantRepository(connection)
            if tenants.get(DEMO_TENANT_ID) is None:
                tenants.create(Tenant(id=DEMO_TENANT_ID, name="Demo shop"))
            ApiKeyRepository(connection).replace_named(
                ApiKey(
                    id=stable_id("key", DEMO_KEY_NAME),
                    tenant_id=DEMO_TENANT_ID,
                    name=DEMO_KEY_NAME,
                    key_hash=key_hash,
                )
            )
            source = SourceRepository(connection, tenant_id=DEMO_TENANT_ID).get(source_id)

        if source is None:
            source = self.catalogue_service.create_source(
                DEMO_TENANT_ID,
                source_type="local_manifest",
                name=DEMO_SOURCE_NAME,
                config={"path": self.settings.demo_source_path},
                source_id=source_id,
            )

        if source.last_synced_at is not None:
            return None
        job = self.catalogue_service.request_sync(DEMO_TENANT_ID, source.id)
        logger.info("Queued the demo catalogue sync", extra={"job_id": job.id})
        return job.id
