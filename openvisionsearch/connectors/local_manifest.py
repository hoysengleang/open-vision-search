"""A JSON Lines manifest plus a folder of images, mounted read-only.

Each line describes one product::

    {"id": "SHOE-123", "title": "Black Running Shoe", "category": "shoes",
     "price": 79.99, "currency": "USD", "in_stock": true,
     "images": ["images/SHOE-123-front.jpg"],
     "source_url": "https://shop.example/products/SHOE-123"}

Image references are paths relative to the source folder, or http(s) URLs.
The manifest is a full snapshot, so a product missing from it was deleted.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from openvisionsearch.connectors.base import (
    Change,
    ChangeOperation,
    ChangePage,
    Connector,
    RecordError,
    SourceProduct,
    ValidationResult,
)
from openvisionsearch.services.image_loader import ImageLoader, RawImage

DEFAULT_MANIFEST_NAME = "catalogue.jsonl"

MAX_MANIFEST_LINE_BYTES = 1024 * 1024
MAX_IMAGES_PER_PRODUCT = 32
MAX_EXTERNAL_ID_LENGTH = 256
MAX_TEXT_LENGTH = 10_000

TEXT_FIELDS = ("title", "description", "category", "brand", "currency")
KNOWN_FIELDS = frozenset(
    {"id", "images", "price", "in_stock", "attributes", "source_url", *TEXT_FIELDS}
)
URL_SCHEMES = ("http", "https")


class ManifestRecordError(ValueError):
    def __init__(self, message: str, *, external_id: Optional[str] = None) -> None:
        super().__init__(message)
        self.external_id = external_id


class LocalManifestConnector(Connector):
    type = "local_manifest"

    def __init__(
        self,
        *,
        source_dir: Path,
        manifest_name: str,
        image_loader: ImageLoader,
    ) -> None:
        self.source_dir = source_dir
        self.manifest_path = source_dir / manifest_name
        self.image_loader = image_loader
        self._checkpoint: Optional[str] = None

    def validate(self) -> ValidationResult:
        if not self.source_dir.is_dir():
            return ValidationResult(
                ok=False,
                message="The source folder does not exist or is not mounted",
                details={"path": str(self.source_dir)},
            )
        if not self.manifest_path.is_file():
            return ValidationResult(
                ok=False,
                message=f"No manifest found; expected {self.manifest_path.name}",
                details={"path": str(self.manifest_path)},
            )
        return ValidationResult(ok=True)

    def iter_changes(self, cursor: Optional[str]) -> ChangePage:
        changes: list[Change] = []
        errors: list[RecordError] = []
        seen: set[str] = set()
        digest = hashlib.sha256()

        with self.manifest_path.open("rb") as manifest:
            for line_number, raw_line in enumerate(manifest, start=1):
                digest.update(raw_line)
                reference = f"line {line_number}"
                try:
                    product = self._parse_line(raw_line)
                except ManifestRecordError as exc:
                    errors.append(
                        RecordError(
                            reference=reference,
                            message=str(exc),
                            external_id=exc.external_id,
                        )
                    )
                    continue
                if product is None:
                    continue
                if product.external_id in seen:
                    errors.append(
                        RecordError(
                            reference=reference,
                            message="Duplicate product id; the first line wins",
                            external_id=product.external_id,
                        )
                    )
                    continue

                seen.add(product.external_id)
                changes.append(
                    Change(
                        operation=ChangeOperation.UPSERT,
                        external_id=product.external_id,
                        product=product,
                    )
                )

        self._checkpoint = "sha256:" + digest.hexdigest()
        return ChangePage(
            changes=tuple(changes),
            errors=tuple(errors),
            next_cursor=self._checkpoint,
            has_more=False,
            complete_snapshot=True,
        )

    def fetch_product(self, external_id: str) -> Optional[SourceProduct]:
        page = self.iter_changes(None)
        return next(
            (
                change.product
                for change in page.changes
                if change.external_id == external_id
            ),
            None,
        )

    def open_image(self, image_ref: str) -> RawImage:
        if _is_url(image_ref):
            return self.image_loader.read_url(image_ref)
        return self.image_loader.read_file(image_ref, root=self.source_dir)

    def checkpoint(self) -> Optional[str]:
        return self._checkpoint

    def public_image_url(self, image_ref: str) -> Optional[str]:
        return image_ref if _is_url(image_ref) else None

    def _parse_line(self, raw_line: bytes) -> Optional[SourceProduct]:
        if len(raw_line) > MAX_MANIFEST_LINE_BYTES:
            raise ManifestRecordError("Line is longer than 1 MB")
        if not raw_line.strip():
            return None

        try:
            record = json.loads(raw_line)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ManifestRecordError(f"Not valid JSON: {exc}") from exc
        if not isinstance(record, dict):
            raise ManifestRecordError("Each line must be a JSON object")

        external_id = _external_id(record.get("id"))
        try:
            return _to_source_product(external_id, record)
        except ManifestRecordError as exc:
            raise ManifestRecordError(str(exc), external_id=external_id) from exc


def _external_id(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ManifestRecordError('Every product needs an "id" string')
    external_id = str(value).strip()
    if not external_id:
        raise ManifestRecordError('Every product needs a non-empty "id"')
    if len(external_id) > MAX_EXTERNAL_ID_LENGTH:
        raise ManifestRecordError(
            f'"id" is longer than {MAX_EXTERNAL_ID_LENGTH} characters'
        )
    return external_id


def _to_source_product(external_id: str, record: dict) -> SourceProduct:
    unknown = sorted(set(record) - KNOWN_FIELDS)
    if unknown:
        raise ManifestRecordError(
            f"Unknown field(s) {', '.join(unknown)}; put custom values under "
            f'"attributes". Known fields: {", ".join(sorted(KNOWN_FIELDS))}'
        )

    text = {name: _optional_text(record, name) for name in TEXT_FIELDS}
    return SourceProduct(
        external_id=external_id,
        images=_images(record.get("images")),
        price=_price(record.get("price")),
        in_stock=_optional_bool(record, "in_stock"),
        attributes=_attributes(record.get("attributes")),
        source_url=_source_url(record.get("source_url")),
        **text,
    )


def _optional_text(record: dict, name: str) -> Optional[str]:
    value = record.get(name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ManifestRecordError(f'"{name}" must be a string')
    value = value.strip()
    if len(value) > MAX_TEXT_LENGTH:
        raise ManifestRecordError(f'"{name}" is longer than {MAX_TEXT_LENGTH} characters')
    return value or None


def _optional_bool(record: dict, name: str) -> Optional[bool]:
    value = record.get(name)
    if value is None or isinstance(value, bool):
        return value
    raise ManifestRecordError(f'"{name}" must be true or false')


def _price(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ManifestRecordError('"price" must be a number')
    if not math.isfinite(value) or value < 0:
        raise ManifestRecordError('"price" must be a finite, non-negative number')
    return float(value)


def _attributes(value: Any) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ManifestRecordError('"attributes" must be an object')
    return value


def _images(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ManifestRecordError('"images" must be a non-empty list of paths or URLs')
    if len(value) > MAX_IMAGES_PER_PRODUCT:
        raise ManifestRecordError(
            f"A product may list at most {MAX_IMAGES_PER_PRODUCT} images"
        )

    images: list[str] = []
    for image in value:
        if not isinstance(image, str) or not image.strip():
            raise ManifestRecordError(
                'Every entry in "images" must be a non-empty string'
            )
        if image.strip() not in images:
            images.append(image.strip())
    return tuple(images)


def _source_url(value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or not _is_url(value.strip()):
        # Clients render this as a link, so anything but http(s) is refused
        # rather than passed through as a possible javascript: URL.
        raise ManifestRecordError('"source_url" must be an http or https URL')
    return value.strip()


def _is_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme.lower() in URL_SCHEMES and bool(parsed.netloc)
