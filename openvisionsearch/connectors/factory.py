"""Validates source configuration and builds the matching connector."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from openvisionsearch.connectors.base import Connector
from openvisionsearch.connectors.local_manifest import (
    DEFAULT_MANIFEST_NAME,
    LocalManifestConnector,
)
from openvisionsearch.core.errors import BadRequestError
from openvisionsearch.models import Source
from openvisionsearch.services.image_loader import ImageLoader

LOCAL_MANIFEST_KEYS = frozenset({"path", "manifest"})


class ConnectorFactory:
    """The one place that turns a stored :class:`Source` into a connector.

    Source configuration is checked when the source is registered, and again
    whenever it is built, so a changed ``SOURCE_ROOT`` cannot widen a path that
    was safe when it was saved.
    """

    types = (LocalManifestConnector.type,)

    def __init__(self, *, source_root: Path, image_loader: ImageLoader) -> None:
        self.source_root = source_root
        self.image_loader = image_loader

    def normalize_config(self, source_type: str, config: dict[str, Any]) -> dict:
        if source_type != LocalManifestConnector.type:
            raise BadRequestError(
                message=f"Unknown source type {source_type!r}",
                code="UNKNOWN_SOURCE_TYPE",
                details={"type": source_type, "available": list(self.types)},
            )
        return self._local_manifest_config(config)

    def build(self, source: Source) -> Connector:
        config = self.normalize_config(source.type, source.config)
        return LocalManifestConnector(
            source_dir=self._resolve_inside_root(config["path"]),
            manifest_name=config["manifest"],
            image_loader=self.image_loader,
        )

    def _local_manifest_config(self, config: dict[str, Any]) -> dict:
        unknown = sorted(set(config) - LOCAL_MANIFEST_KEYS)
        if unknown:
            raise _invalid_config(
                f"Unknown config key(s) for local_manifest: {', '.join(unknown)}",
                allowed=sorted(LOCAL_MANIFEST_KEYS),
            )

        path = config.get("path")
        if not isinstance(path, str) or not path.strip():
            raise _invalid_config(
                'local_manifest needs "path": a folder relative to SOURCE_ROOT',
                allowed=sorted(LOCAL_MANIFEST_KEYS),
            )

        manifest = config.get("manifest", DEFAULT_MANIFEST_NAME)
        if (
            not isinstance(manifest, str)
            or not manifest.strip()
            or Path(manifest).name != manifest
        ):
            raise _invalid_config(
                '"manifest" must be a file name inside the source folder',
                allowed=sorted(LOCAL_MANIFEST_KEYS),
            )

        self._resolve_inside_root(path.strip())
        return {"path": path.strip(), "manifest": manifest}

    def _resolve_inside_root(self, path: str) -> Path:
        # realpath follows symlinks, so a link inside the root that points
        # outside it is refused too. An absolute ``path`` replaces the root in
        # join() and is then held to the same check.
        root = os.path.realpath(self.source_root)
        resolved = os.path.realpath(os.path.join(root, path))
        if resolved != root and not resolved.startswith(root + os.sep):
            raise BadRequestError(
                message="Source path must be inside SOURCE_ROOT",
                code="SOURCE_PATH_NOT_ALLOWED",
                details={"path": path, "source_root": root},
            )
        return Path(resolved)


def _invalid_config(message: str, *, allowed: list) -> BadRequestError:
    return BadRequestError(
        message=message,
        code="INVALID_SOURCE_CONFIG",
        details={"allowed_keys": allowed},
    )
