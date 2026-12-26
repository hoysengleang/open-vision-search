"""Search and feedback events. Neither ever holds a shopper's query image."""

from __future__ import annotations

import sqlite3
from typing import Optional

from openvisionsearch.db.repositories._mapping import from_iso, from_json, to_iso, to_json
from openvisionsearch.db.repositories._scoped import TenantScopedRepository
from openvisionsearch.models import FeedbackEvent, SearchEvent


class SearchEventRepository(TenantScopedRepository):
    def create(self, event: SearchEvent) -> SearchEvent:
        self._require_same_tenant(event.tenant_id)
        self.connection.execute(
            "INSERT INTO search_events"
            " (id, tenant_id, search_type, filters, result_count, latency_ms,"
            "  engine, model_version, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                event.id,
                self.tenant_id,
                event.search_type,
                to_json(event.filters),
                event.result_count,
                event.latency_ms,
                event.engine,
                event.model_version,
                to_iso(event.created_at),
            ),
        )
        return event

    def get(self, search_id: str) -> Optional[SearchEvent]:
        row = self.connection.execute(
            "SELECT * FROM search_events WHERE id = ? AND tenant_id = ?",
            (search_id, self.tenant_id),
        ).fetchone()
        return None if row is None else self._to_event(row)

    def _to_event(self, row: sqlite3.Row) -> SearchEvent:
        return SearchEvent(
            id=row["id"],
            tenant_id=row["tenant_id"],
            search_type=row["search_type"],
            filters=from_json(row["filters"]),
            result_count=row["result_count"],
            latency_ms=row["latency_ms"],
            engine=row["engine"],
            model_version=row["model_version"],
            created_at=from_iso(row["created_at"]),
        )


class FeedbackEventRepository(TenantScopedRepository):
    def create(self, event: FeedbackEvent) -> FeedbackEvent:
        self._require_same_tenant(event.tenant_id)
        self.connection.execute(
            "INSERT INTO feedback_events"
            " (id, tenant_id, search_id, event, product_id, position, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                event.id,
                self.tenant_id,
                event.search_id,
                event.event.value,
                event.product_id,
                event.position,
                to_iso(event.created_at),
            ),
        )
        return event

    def count_for_search(self, search_id: str) -> int:
        row = self.connection.execute(
            "SELECT COUNT(*) AS total FROM feedback_events"
            " WHERE tenant_id = ? AND search_id = ?",
            (self.tenant_id, search_id),
        ).fetchone()
        return int(row["total"])
