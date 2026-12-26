"""SQLite-backed exact vector search for the default single-node deployment.

The native engine deliberately favours correctness and a small dependency
surface over approximate-search complexity. Vectors remain durable in SQLite
and are cached per tenant and model version after their first query.
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
from threading import RLock
from typing import Any, Optional

import numpy as np

from openvisionsearch.db import transaction
from openvisionsearch.db.repositories import VectorRepository
from openvisionsearch.models import VectorRecord
from openvisionsearch.search_engines.base import (
    EngineHealth,
    SearchEngine,
    VectorHit,
    VectorSearchRequest,
)

RANGE_OPERATORS = frozenset({"gt", "gte", "lt", "lte"})
PRODUCT_FILTER_FIELDS = frozenset({"brand", "category", "in_stock", "price"})


#: SQL for the scalar product columns a filter may name. Only ``price`` is
#: numeric, so it is the only column a range filter can match.
COLUMN_FILTERS = {"brand": "brand", "category": "category", "in_stock": "in_stock"}
NUMERIC_COLUMNS = {"price": "price"}
RANGE_SQL = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
#: Far below any meaningful difference in similarity, far above float noise.
SCORE_DECIMALS = 6


def ranking_key(scores):
    """Scores as compared for ordering; returned scores stay exact."""
    return np.round(scores, SCORE_DECIMALS)


@dataclass(frozen=True)
class _VectorIndex:
    """One tenant's vectors for one model, ready for a matrix product.

    Rows are in vector-id order, so a row's position doubles as the tie-break
    for equal scores.
    """

    vector_ids: tuple[str, ...]
    product_ids: tuple[str, ...]
    image_ids: tuple[str, ...]
    matrix: np.ndarray
    #: Distinct products, and for each row the position of its product in it.
    product_keys: tuple[str, ...]
    product_positions: np.ndarray
    product_lookup: dict


class NativeSearchEngine(SearchEngine):
    """Persistent exact cosine search with mandatory tenant scope."""

    name = "native"

    def __init__(
        self,
        connection: sqlite3.Connection,
        *,
        lock: Optional[RLock] = None,
    ) -> None:
        self.connection = connection
        self._cache: dict[tuple[str, str], _VectorIndex] = {}
        # Pass the Database lock when other code shares this connection, so an
        # engine write can never interleave with another thread's transaction.
        self._lock = lock or RLock()

    def upsert(self, records: list[VectorRecord]) -> None:
        if not records:
            return

        tenant_ids = {record.tenant_id.strip() for record in records}
        if "" in tenant_ids or len(tenant_ids) != 1:
            raise ValueError("A native-engine upsert must contain exactly one tenant")

        for record in records:
            if not record.model_version.strip():
                raise ValueError("A stored vector must name a model version")
            self._validated_vector(record.vector, expected_dimension=record.dimension)

        tenant_id = next(iter(tenant_ids))
        with self._lock, transaction(self.connection):
            repository = VectorRepository(self.connection, tenant_id=tenant_id)
            new_dimensions: dict[str, set[int]] = {}
            for record in records:
                new_dimensions.setdefault(record.model_version, set()).add(
                    record.dimension
                )
            for model_version, dimensions in new_dimensions.items():
                dimensions.update(repository.dimensions_for_model(model_version))
                if len(dimensions) != 1:
                    raise ValueError(
                        f"Model {model_version!r} cannot mix vector dimensions: "
                        f"{sorted(dimensions)}"
                    )

            repository.upsert_many(records)
            self._invalidate_tenant(tenant_id)

    def delete(self, tenant_id: str, vector_ids: list[str]) -> None:
        with self._lock, transaction(self.connection):
            VectorRepository(self.connection, tenant_id=tenant_id).delete(vector_ids)
            self._invalidate_tenant(tenant_id)

    def delete_for_product(self, tenant_id: str, product_id: str) -> None:
        with self._lock, transaction(self.connection):
            VectorRepository(self.connection, tenant_id=tenant_id).delete_for_product(
                product_id
            )
            self._invalidate_tenant(tenant_id)

    def search(self, request: VectorSearchRequest) -> list[VectorHit]:
        query, query_norm = self._validated_vector(request.vector)
        self._validate_filters(request.filters)

        with self._lock:
            index = self._vectors_for(request.tenant_id, request.model_version)
            if not index.vector_ids:
                return []
            allowed_products = self._allowed_products(request, index)

        if index.matrix.shape[1] != len(query):
            raise ValueError(
                "Stored vector dimension does not match the query for model "
                f"{request.model_version!r}"
            )

        candidates = np.flatnonzero(allowed_products[index.product_positions])
        if candidates.size == 0:
            return []

        query_array = np.asarray(query, dtype=np.float32) / np.float32(query_norm)
        # One BLAS pass over the whole matrix beats copying the candidate rows
        # out first, even when filters leave only a few of them.
        candidate_scores = (index.matrix @ query_array)[candidates]
        # Order by rounded scores: BLAS may sum in a different order on another
        # CPU, and identical images must not swap places between machines.
        ranking = ranking_key(candidate_scores)
        count = min(request.limit, candidates.size)
        if count < candidates.size:
            # Keep everything tied with the k-th best score, so the final
            # (score, vector id) ordering is exact even at the cut-off.
            kth_best = np.partition(ranking, candidates.size - count)[
                candidates.size - count
            ]
            keep = ranking >= kth_best
            candidates = candidates[keep]
            candidate_scores, ranking = candidate_scores[keep], ranking[keep]

        order = np.lexsort((candidates, -ranking))[:count]
        return [
            VectorHit(
                vector_id=index.vector_ids[position],
                product_id=index.product_ids[position],
                image_id=index.image_ids[position],
                score=float(score),
            )
            for position, score in zip(candidates[order], candidate_scores[order])
        ]

    def _allowed_products(
        self,
        request: VectorSearchRequest,
        index: _VectorIndex,
    ) -> np.ndarray:
        """Which of the index's products may appear, as a boolean mask.

        Product metadata changes without touching vectors, so it is read from
        SQLite on every search; only product ids come back, through indexed
        columns, never whole rows.
        """
        if request.filters:
            clauses, parameters = (
                ["tenant_id = ?", "deleted_at IS NULL"],
                [request.tenant_id],
            )
            for field, expected in request.filters.items():
                clause, values = self._filter_sql(field, expected)
                clauses.append(clause)
                parameters.extend(values)
            rows = self.connection.execute(
                f"SELECT id FROM products WHERE {' AND '.join(clauses)}",
                parameters,
            ).fetchall()
            allowed = np.zeros(len(index.product_keys), dtype=bool)
            for row in rows:
                position = index.product_lookup.get(row[0])
                if position is not None:
                    allowed[position] = True
        else:
            # Deleted products normally lose their vectors too; this guards
            # the moment in between, and costs one small indexed query.
            allowed = np.ones(len(index.product_keys), dtype=bool)
            for row in self.connection.execute(
                "SELECT id FROM products WHERE tenant_id = ? AND deleted_at IS NOT NULL",
                (request.tenant_id,),
            ):
                position = index.product_lookup.get(row[0])
                if position is not None:
                    allowed[position] = False

        for product_id in request.exclude_product_ids:
            position = index.product_lookup.get(product_id)
            if position is not None:
                allowed[position] = False
        return allowed

    @staticmethod
    def _filter_sql(field: str, expected: Any) -> tuple[str, list]:
        """One validated filter as a SQL condition with bound parameters."""
        if field in COLUMN_FILTERS or field in NUMERIC_COLUMNS:
            expression = COLUMN_FILTERS.get(field) or NUMERIC_COLUMNS[field]
            parameters: list = []
            numeric_guard = None
        else:
            components = field.removeprefix("attributes.").split(".")
            path = "$" + "".join(f'."{component}"' for component in components)
            expression, parameters = "json_extract(attributes, ?)", [path]
            numeric_guard = ("json_type(attributes, ?) IN ('integer', 'real')", [path])

        if isinstance(expected, dict):
            if field in COLUMN_FILTERS:
                # Only numbers have an order; a range on text or stock matches
                # nothing rather than comparing across types.
                return "0", []
            conditions, values = [], []
            if numeric_guard is not None:
                conditions.append(numeric_guard[0])
                values.extend(numeric_guard[1])
            for operator, bound in expected.items():
                conditions.append(f"{expression} {RANGE_SQL[operator]} ?")
                values.extend([*parameters, bound])
            return "(" + " AND ".join(conditions) + ")", values

        if isinstance(expected, (list, tuple)):
            placeholders = ", ".join("?" for _ in expected)
            return f"{expression} IN ({placeholders})", [*parameters, *expected]

        return f"{expression} = ?", [*parameters, expected]

    def health(self) -> EngineHealth:
        try:
            self.connection.execute("SELECT 1").fetchone()
        except sqlite3.Error as exc:
            return EngineHealth(name=self.name, healthy=False, detail=str(exc))
        return EngineHealth(name=self.name, healthy=True)

    def _vectors_for(
        self,
        tenant_id: str,
        model_version: str,
    ) -> _VectorIndex:
        key = (tenant_id, model_version)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        rows = VectorRepository(self.connection, tenant_id=tenant_id).raw_for_model(
            model_version
        )
        if not rows:
            loaded = _VectorIndex(
                (), (), (), np.empty((0, 0), dtype=np.float32), (), np.empty(0, int), {}
            )
            self._cache[key] = loaded
            return loaded

        dimensions = {row["dimension"] for row in rows}
        if len(dimensions) != 1:
            raise ValueError(
                f"Model {model_version!r} has inconsistent stored vector dimensions"
            )
        dimension = dimensions.pop()
        if any(len(row["vector"]) != dimension * 4 for row in rows):
            raise ValueError(f"A stored vector for {model_version!r} is truncated")

        # Straight from the stored little-endian float32 bytes to one matrix,
        # without a Python float per value.
        matrix = np.frombuffer(b"".join(row["vector"] for row in rows), dtype="<f4")
        matrix = matrix.reshape(len(rows), dimension).astype(np.float32)
        if not np.isfinite(matrix).all():
            raise ValueError("A stored vector contains non-finite values")
        norms = np.linalg.norm(matrix, axis=1)
        if (norms == 0).any():
            raise ValueError("A stored vector is all zeros")
        matrix = np.ascontiguousarray(matrix / norms[:, None], dtype=np.float32)
        matrix.flags.writeable = False

        product_ids = tuple(row["product_id"] for row in rows)
        product_lookup: dict[str, int] = {}
        for product_id in product_ids:
            product_lookup.setdefault(product_id, len(product_lookup))
        loaded = _VectorIndex(
            vector_ids=tuple(row["id"] for row in rows),
            product_ids=product_ids,
            image_ids=tuple(row["image_id"] for row in rows),
            matrix=matrix,
            product_keys=tuple(product_lookup),
            product_positions=np.fromiter(
                (product_lookup[product_id] for product_id in product_ids),
                dtype=np.int64,
                count=len(product_ids),
            ),
            product_lookup=product_lookup,
        )
        self._cache[key] = loaded
        return loaded

    def _invalidate_tenant(self, tenant_id: str) -> None:
        stale = [key for key in self._cache if key[0] == tenant_id]
        for key in stale:
            del self._cache[key]

    @staticmethod
    def _validated_vector(
        values: list,
        *,
        expected_dimension: int | None = None,
    ) -> tuple[tuple[float, ...], float]:
        if expected_dimension is not None and len(values) != expected_dimension:
            raise ValueError(
                f"Vector length {len(values)} does not match dimension "
                f"{expected_dimension}"
            )
        try:
            vector = tuple(float(value) for value in values)
        except (TypeError, ValueError) as exc:
            raise ValueError("A vector may contain only numbers") from exc
        if not vector or not all(math.isfinite(value) for value in vector):
            raise ValueError("A vector must contain finite numeric values")
        norm = math.sqrt(math.fsum(value * value for value in vector))
        if norm == 0:
            raise ValueError("A zero vector cannot be searched or stored")
        return vector, norm

    @staticmethod
    def _validate_filters(filters: dict) -> None:
        for field, expected in filters.items():
            if field not in PRODUCT_FILTER_FIELDS and not field.startswith("attributes."):
                raise ValueError(f"Unsupported native-engine filter field: {field!r}")
            if field == "attributes." or ".." in field or '"' in field:
                raise ValueError(f"Invalid native-engine filter field: {field!r}")

            if isinstance(expected, (str, int, float, bool)):
                continue
            if isinstance(expected, (list, tuple)):
                if not expected or not all(
                    isinstance(value, type(expected[0])) for value in expected
                ):
                    raise ValueError(
                        f"List filter for {field!r} must be non-empty and homogeneous"
                    )
                continue
            if isinstance(expected, dict):
                if not expected or set(expected) - RANGE_OPERATORS:
                    raise ValueError(
                        f"Range filter for {field!r} accepts only "
                        f"{', '.join(sorted(RANGE_OPERATORS))}"
                    )
                if not all(
                    isinstance(value, (int, float)) and not isinstance(value, bool)
                    for value in expected.values()
                ):
                    raise ValueError(f"Range filter for {field!r} requires numbers")
                continue
            raise ValueError(f"Unsupported native-engine filter value for {field!r}")
