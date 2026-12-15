"""Embedding abstraction package."""

from openvisionsearch.embedding.base import EmbeddingModelMetadata, EmbeddingProvider
from openvisionsearch.embedding.manager import EmbeddingManager

__all__ = ["EmbeddingManager", "EmbeddingModelMetadata", "EmbeddingProvider"]
