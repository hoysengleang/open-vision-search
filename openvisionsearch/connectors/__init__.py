"""Catalogue connectors: read a merchant source in one canonical shape."""

from openvisionsearch.connectors.base import (
    Change,
    ChangeOperation,
    ChangePage,
    Connector,
    RecordError,
    SourceProduct,
    ValidationResult,
)
from openvisionsearch.connectors.factory import ConnectorFactory
from openvisionsearch.connectors.local_manifest import LocalManifestConnector

__all__ = [
    "Change",
    "ChangeOperation",
    "ChangePage",
    "Connector",
    "ConnectorFactory",
    "LocalManifestConnector",
    "RecordError",
    "SourceProduct",
    "ValidationResult",
]
