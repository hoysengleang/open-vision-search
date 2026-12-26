"""Tenant-scoped data access.

Every repository except the tenant and API key ones requires a tenant id at
construction, so a query cannot be written without a scope.
"""

from openvisionsearch.db.repositories.analytics import (
    FeedbackEventRepository,
    SearchEventRepository,
)
from openvisionsearch.db.repositories.jobs import JobRepository
from openvisionsearch.db.repositories.products import (
    ProductImageRepository,
    ProductRepository,
)
from openvisionsearch.db.repositories.sources import SourceRepository
from openvisionsearch.db.repositories.tenants import ApiKeyRepository, TenantRepository
from openvisionsearch.db.repositories.text_vectors import TextVectorRepository
from openvisionsearch.db.repositories.vectors import VectorRepository

__all__ = [
    "ApiKeyRepository",
    "FeedbackEventRepository",
    "JobRepository",
    "ProductImageRepository",
    "ProductRepository",
    "SearchEventRepository",
    "SourceRepository",
    "TenantRepository",
    "TextVectorRepository",
    "VectorRepository",
]
