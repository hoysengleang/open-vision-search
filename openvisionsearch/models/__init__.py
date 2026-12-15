"""Domain models.

Plain dataclasses with no dependency on FastAPI, SQLite, or any search engine,
so the domain rules stay testable on their own.
"""

from openvisionsearch.models.analytics import (
    FeedbackEvent,
    FeedbackEventType,
    SearchEvent,
)
from openvisionsearch.models.job import Job, JobStatus, JobType
from openvisionsearch.models.product import EmbeddingStatus, Product, ProductImage
from openvisionsearch.models.source import Source, SourceStatus
from openvisionsearch.models.tenant import ApiKey, Tenant, TenantStatus
from openvisionsearch.models.vector import ModelVersion, VectorRecord

__all__ = [
    "ApiKey",
    "EmbeddingStatus",
    "FeedbackEvent",
    "FeedbackEventType",
    "Job",
    "JobStatus",
    "JobType",
    "ModelVersion",
    "Product",
    "ProductImage",
    "SearchEvent",
    "Source",
    "SourceStatus",
    "Tenant",
    "TenantStatus",
    "VectorRecord",
]
