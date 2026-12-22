"""Tenant-scoped authentication."""

from openvisionsearch.auth.api_keys import (
    API_KEY_PREFIX,
    AuthenticatedPrincipal,
    authenticate,
    generate_api_key,
    hash_api_key,
    hash_presented_key,
)

__all__ = [
    "API_KEY_PREFIX",
    "AuthenticatedPrincipal",
    "authenticate",
    "generate_api_key",
    "hash_api_key",
    "hash_presented_key",
]
