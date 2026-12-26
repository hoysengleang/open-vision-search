"""Authentication for the /v1 API.

The tenant always comes from the API key, never from the request: a caller
cannot name another tenant's id and have it honoured.
"""

from __future__ import annotations

from typing import Optional

from fastapi import Depends, Security
from fastapi.security import APIKeyHeader

from openvisionsearch.auth import (
    AuthenticatedPrincipal,
    authenticate,
    hash_presented_key,
)
from openvisionsearch.core.errors import ForbiddenError
from openvisionsearch.db.database import Database
from openvisionsearch.db.repositories import ApiKeyRepository, TenantRepository
from openvisionsearch.dependencies import get_database

tenant_api_key_header = APIKeyHeader(
    name="X-API-Key",
    scheme_name="TenantApiKey",
    auto_error=False,
    description="A tenant key, or ADMIN_API_KEY for tenant management.",
)


def get_principal(
    presented_key: Optional[str] = Security(tenant_api_key_header),
    database: Database = Depends(get_database),
) -> AuthenticatedPrincipal:
    # Slow for a key's first request, so it stays outside the database lock.
    key_hash = hash_presented_key(presented_key)
    with database.write() as connection:
        return authenticate(
            key_hash,
            api_key_repository=ApiKeyRepository(connection),
            tenant_repository=TenantRepository(connection),
        )


def get_tenant_id(principal: AuthenticatedPrincipal = Depends(get_principal)) -> str:
    return principal.require_tenant()


def require_admin(
    principal: AuthenticatedPrincipal = Depends(get_principal),
) -> AuthenticatedPrincipal:
    if not principal.is_admin:
        raise ForbiddenError(
            message="This endpoint requires the administrative key (ADMIN_API_KEY)",
            code="ADMIN_KEY_REQUIRED",
        )
    return principal
