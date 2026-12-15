"""The contract every catalogue connector implements.

A connector reads one merchant source and reports products in a canonical
shape. It never writes to storage and never embeds anything; synchronisation
owns both, so every connector inherits the same correctness rules.
"""

from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, ClassVar, Optional

from openvisionsearch.services.image_loader import RawImage


class ChangeOperation(str, Enum):
    UPSERT = "upsert"
    DELETE = "delete"


@dataclass(frozen=True)
class SourceProduct:
    """One product as the source describes it, before it gets a local id."""

    external_id: str
    images: tuple[str, ...]
    title: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    brand: Optional[str] = None
    price: Optional[float] = None
    currency: Optional[str] = None
    in_stock: Optional[bool] = None
    attributes: dict[str, Any] = field(default_factory=dict)
    source_url: Optional[str] = None

    def content_hash(self) -> str:
        """Hash of every searchable field and the ordered image references.

        Image bytes are hashed separately when they are read, so an image that
        changes behind an unchanged reference is still caught.
        """
        canonical = json.dumps(
            {
                "attributes": self.attributes,
                "brand": self.brand,
                "category": self.category,
                "currency": self.currency,
                "description": self.description,
                "external_id": self.external_id,
                "images": list(self.images),
                "in_stock": self.in_stock,
                "price": self.price,
                "source_url": self.source_url,
                "title": self.title,
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Change:
    operation: ChangeOperation
    external_id: str
    product: Optional[SourceProduct] = None


@dataclass(frozen=True)
class RecordError:
    """A source record that could not be read.

    ``external_id`` is known when the record named itself before failing. A
    record without one could be any product, which is why sync then refuses to
    delete anything on that run.
    """

    reference: str
    message: str
    external_id: Optional[str] = None


@dataclass(frozen=True)
class ChangePage:
    changes: tuple[Change, ...]
    errors: tuple[RecordError, ...] = ()
    next_cursor: Optional[str] = None
    has_more: bool = False
    #: True when the pages list every live product, so a product that is
    #: absent has been removed at the source.
    complete_snapshot: bool = False


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    message: str = ""
    details: dict[str, Any] = field(default_factory=dict)


class Connector(ABC):
    type: ClassVar[str]

    @abstractmethod
    def validate(self) -> ValidationResult:
        """Check that the source is reachable and readable."""

    @abstractmethod
    def iter_changes(self, cursor: Optional[str]) -> ChangePage:
        """Return the next page of changes after ``cursor``."""

    @abstractmethod
    def fetch_product(self, external_id: str) -> Optional[SourceProduct]:
        """Read one product, or None when the source no longer has it."""

    @abstractmethod
    def open_image(self, image_ref: str) -> RawImage:
        """Read one image's bytes through the shared image safety checks."""

    @abstractmethod
    def checkpoint(self) -> Optional[str]:
        """A cursor to resume from on the next run, if the source has one."""

    def public_image_url(self, image_ref: str) -> Optional[str]:
        """The image's own public URL, when the reference already is one."""
        return None
