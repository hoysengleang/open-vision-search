"""API key issuing and verification.

Keys are stored only as PBKDF2 hashes, so a leaked database does not expose
working credentials, even when a person chose the key (ADR 0012).
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import pbkdf2_hmac
from hmac import compare_digest
from typing import Optional

from openvisionsearch.core.config import MIN_API_KEY_LENGTH
from openvisionsearch.core.errors import UnauthorizedError
from openvisionsearch.models import Tenant

API_KEY_PREFIX = "ovs_"
API_KEY_BYTES = 32

#: Changing either value makes every stored key stop working.
KEY_HASH_ITERATIONS = 600_000
#: Shared by all keys, because a key is found by looking up its hash.
KEY_HASH_SALT = b"openvisionsearch/api-key/v1"


def generate_api_key() -> str:
    """Return a new plaintext key. Store only its hash."""
    return f"{API_KEY_PREFIX}{secrets.token_urlsafe(API_KEY_BYTES)}"


def hash_api_key(api_key: str) -> str:
    """Hash a key for storage or lookup.

    The first call for a key is slow on purpose (about 0.1 s), so never make it
    while holding the database lock.
    """
    return _derive(api_key.strip())


@lru_cache(maxsize=1024)
def _derive(api_key: str) -> str:
    # Cached so only a key's first request pays. Revoking still works at once:
    # the hash is looked up in the database every time.
    return pbkdf2_hmac(
        "sha256", api_key.encode("utf-8"), KEY_HASH_SALT, KEY_HASH_ITERATIONS
    ).hex()


def hash_presented_key(presented_key: Optional[str]) -> str:
    """Hash the key from a request, refusing one that cannot be valid."""
    if not presented_key or not presented_key.strip():
        raise UnauthorizedError(message="An API key is required")
    if len(presented_key.strip()) < MIN_API_KEY_LENGTH:
        raise UnauthorizedError(message="Unknown API key")
    return hash_api_key(presented_key)


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """Who is making the request, and which tenant they may touch."""

    api_key_id: str
    tenant_id: Optional[str]
    is_admin: bool

    def require_tenant(self) -> str:
        """Return the tenant id, refusing administrative keys.

        Administrative keys manage tenants; they deliberately own no catalogue
        data, so they cannot stand in for a tenant on a search or index call.
        """
        if self.is_admin or self.tenant_id is None:
            raise UnauthorizedError(
                message="This endpoint requires a tenant-scoped API key",
                code="TENANT_KEY_REQUIRED",
            )
        return self.tenant_id


def authenticate(
    key_hash: str,
    *,
    api_key_repository,
    tenant_repository,
) -> AuthenticatedPrincipal:
    """Resolve the hash of a presented key to a principal, or refuse."""
    stored_key = api_key_repository.get_by_hash(key_hash)
    if stored_key is None:
        raise UnauthorizedError(message="Unknown API key")

    # The lookup already matched on the hash; this guards against a repository
    # that returns a near-miss row.
    if not compare_digest(stored_key.key_hash, key_hash):
        raise UnauthorizedError(message="Unknown API key")

    if stored_key.tenant_id is not None:
        tenant: Optional[Tenant] = tenant_repository.get(stored_key.tenant_id)
        if tenant is None:
            raise UnauthorizedError(message="Unknown API key")
        if not tenant.is_active:
            raise UnauthorizedError(
                message="This tenant is suspended",
                code="TENANT_SUSPENDED",
            )

    api_key_repository.touch(stored_key.id, datetime.now(timezone.utc))

    return AuthenticatedPrincipal(
        api_key_id=stored_key.id,
        tenant_id=stored_key.tenant_id,
        is_admin=stored_key.is_admin,
    )
