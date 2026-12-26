"""Startup bootstrap: environment keys, the demo tenant, interrupted jobs."""

import pytest
from pydantic import ValidationError

from openvisionsearch.auth import hash_api_key
from openvisionsearch.core.config import Settings
from openvisionsearch.db.repositories import ApiKeyRepository, JobRepository
from openvisionsearch.models import Job, JobType
from openvisionsearch.services.bootstrap_service import DEMO_TENANT_ID
from tests.v1_helpers import RED, product


def demo_settings(v1, **overrides) -> Settings:
    return Settings(
        SOURCE_ROOT=v1.source_root,
        DEMO_API_KEY="demo-key-for-tests",
        DEMO_SOURCE_PATH="catalogue",
        **overrides,
    )


def test_the_demo_tenant_is_created_and_synced_once(v1) -> None:
    shop = v1.shop("catalogue")
    shop.write([product("RED", shop.image("red.png", RED))])
    bootstrap = v1.bootstrap(demo_settings(v1))

    first = bootstrap.prepare_demo("demo-key-for-tests")
    second = bootstrap.prepare_demo("demo-key-for-tests")

    assert first is not None
    assert second is None, "a synced demo must not be re-synced on every start"
    assert v1.catalogue.get_job(DEMO_TENANT_ID, first).status.value == "succeeded"
    response = v1.client().get(
        "/v1/products", headers={"X-API-Key": "demo-key-for-tests"}
    )
    assert response.json()["total"] == 1


def test_a_failed_demo_sync_is_retried_on_the_next_start(v1) -> None:
    bootstrap = v1.bootstrap(demo_settings(v1))

    first = bootstrap.prepare_demo("demo-key-for-tests")
    shop = v1.shop("catalogue")
    shop.write([product("RED", shop.image("red.png", RED))])
    second = bootstrap.prepare_demo("demo-key-for-tests")

    assert v1.catalogue.get_job(DEMO_TENANT_ID, first).status.value == "failed"
    assert v1.catalogue.get_job(DEMO_TENANT_ID, second).status.value == "succeeded"


def test_changing_an_environment_key_revokes_the_old_one(v1) -> None:
    bootstrap = v1.bootstrap()

    bootstrap.register_admin_key("first-admin-key-value")
    bootstrap.register_admin_key("second-admin-key-value")

    with v1.database.session() as connection:
        keys = ApiKeyRepository(connection)
        assert keys.get_by_hash(hash_api_key("first-admin-key-value")) is None
        assert keys.get_by_hash(hash_api_key("second-admin-key-value")).is_admin


def test_jobs_left_running_by_a_crash_are_failed_at_startup(v1) -> None:
    tenant_id, _ = v1.tenant()
    with v1.database.write() as connection:
        JobRepository(connection, tenant_id=tenant_id).create(
            Job(id="job_orphan", tenant_id=tenant_id, type=JobType.SYNC_SOURCE)
        )

    assert v1.bootstrap().fail_interrupted_jobs() == 1

    job = v1.catalogue.get_job(tenant_id, "job_orphan")
    assert job.status.value == "failed"
    assert "restarted" in job.error


def test_the_demo_key_is_refused_in_production() -> None:
    with pytest.raises(ValidationError, match="DEMO_API_KEY"):
        Settings(APP_ENV="production", DEMO_API_KEY="demo-key-for-tests")


def test_environment_keys_must_not_be_trivially_short() -> None:
    with pytest.raises(ValidationError, match="at least 16"):
        Settings(ADMIN_API_KEY="admin")


def test_a_new_model_version_queues_a_resync_at_startup(v1) -> None:
    tenant_id, _ = v1.tenant()
    shop = v1.shop()
    shop.write([product("RED", shop.image("red.png", RED))])
    source_id = v1.source(tenant_id, shop)
    v1.sync(tenant_id, source_id)
    bootstrap = v1.bootstrap()

    assert bootstrap.resync_outdated_sources() == [], "nothing changed yet"

    v1.embedding_manager.model_version = "fake:colour@v2"
    [job_id] = bootstrap.resync_outdated_sources()

    job = v1.catalogue.get_job(tenant_id, job_id)
    assert job.status.value == "succeeded"
    assert job.progress["images_embedded"] == 1
