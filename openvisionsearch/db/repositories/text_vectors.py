"""Product text vectors: one per product and model, for title matching."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

import numpy as np

from openvisionsearch.db.repositories._mapping import to_iso
from openvisionsearch.db.repositories._scoped import TenantScopedRepository
from openvisionsearch.db.repositories.vectors import pack_vector

#: Keep each IN list well under SQLite's oldest parameter limit (999).
LOOKUP_CHUNK = 500


class TextVectorRepository(TenantScopedRepository):
    def upsert(
        self,
        product_id: str,
        *,
        model_version: str,
        vector: list,
        text_hash: str,
    ) -> None:
        self.connection.execute(
            "INSERT INTO product_text_vectors"
            " (tenant_id, product_id, model_version, dimension, vector, text_hash,"
            "  created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (tenant_id, product_id, model_version) DO UPDATE SET"
            "  dimension = excluded.dimension,"
            "  vector = excluded.vector,"
            "  text_hash = excluded.text_hash,"
            "  created_at = excluded.created_at",
            (
                self.tenant_id,
                product_id,
                model_version,
                len(vector),
                pack_vector(vector),
                text_hash,
                to_iso(datetime.now(timezone.utc)),
            ),
        )

    def text_hash(self, product_id: str, model_version: str) -> Optional[str]:
        row = self.connection.execute(
            "SELECT text_hash FROM product_text_vectors"
            " WHERE tenant_id = ? AND product_id = ? AND model_version = ?",
            (self.tenant_id, product_id, model_version),
        ).fetchone()
        return None if row is None else row["text_hash"]

    def delete(self, product_id: str) -> None:
        self.connection.execute(
            "DELETE FROM product_text_vectors WHERE tenant_id = ? AND product_id = ?",
            (self.tenant_id, product_id),
        )

    def matrix_for(self, product_ids: list, model_version: str) -> dict:
        """Product id to unit-length float32 vector, for the ids that have one."""
        found: dict = {}
        for start in range(0, len(product_ids), LOOKUP_CHUNK):
            chunk = product_ids[start : start + LOOKUP_CHUNK]
            placeholders = ",".join("?" for _ in chunk)
            rows = self.connection.execute(
                "SELECT product_id, vector FROM product_text_vectors"
                " WHERE tenant_id = ? AND model_version = ?"
                f" AND product_id IN ({placeholders})",
                (self.tenant_id, model_version, *chunk),
            ).fetchall()
            for row in rows:
                vector = np.frombuffer(row["vector"], dtype="<f4").astype(np.float32)
                norm = np.linalg.norm(vector)
                if norm > 0 and np.isfinite(norm):
                    found[row["product_id"]] = vector / norm
        return found
