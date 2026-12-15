"""Time the native engine on a synthetic catalogue.

    python benchmarks/native_engine.py --products 20000 --images-per-product 2

Measures the first search after a restart (vectors loaded from SQLite) and the
steady-state search latency, with and without a filter. The vectors are random,
so this measures speed only, never relevance.
"""

from __future__ import annotations

import argparse
import statistics
import tempfile
import time
from pathlib import Path

import numpy as np

from openvisionsearch.db import transaction
from openvisionsearch.db.database import Database
from openvisionsearch.db.repositories import (
    ProductImageRepository,
    ProductRepository,
    SourceRepository,
    TenantRepository,
)
from openvisionsearch.models import Product, ProductImage, Source, Tenant, VectorRecord
from openvisionsearch.search_engines import NativeSearchEngine
from openvisionsearch.search_engines.base import VectorSearchRequest

MODEL = "bench:random@1"
TENANT = "bench"


def populate(database: Database, *, products: int, images: int, dimension: int) -> None:
    rng = np.random.default_rng(7)
    engine = NativeSearchEngine(database.connection, lock=database.lock)
    with transaction(database.connection):
        TenantRepository(database.connection).create(Tenant(id=TENANT, name="Bench"))
        SourceRepository(database.connection, tenant_id=TENANT).create(
            Source(id="src", tenant_id=TENANT, type="local_manifest", name="Bench")
        )
    batch = 2_000
    for start in range(0, products, batch):
        with transaction(database.connection):
            product_repo = ProductRepository(database.connection, tenant_id=TENANT)
            image_repo = ProductImageRepository(database.connection, tenant_id=TENANT)
            records = []
            for index in range(start, min(start + batch, products)):
                product_id = f"p{index}"
                product_repo.upsert(
                    Product(
                        id=product_id,
                        tenant_id=TENANT,
                        source_id="src",
                        external_id=product_id,
                        content_hash="x",
                        category=("shoes", "bags", "watches", "mugs")[index % 4],
                        price=float(index % 200),
                        in_stock=index % 3 != 0,
                    )
                )
                for image in range(images):
                    image_id = f"{product_id}-{image}"
                    image_repo.upsert(
                        ProductImage(
                            id=image_id,
                            tenant_id=TENANT,
                            product_id=product_id,
                            source_uri=f"{image}.jpg",
                        )
                    )
                    records.append(
                        VectorRecord(
                            id=f"v-{image_id}",
                            tenant_id=TENANT,
                            product_id=product_id,
                            image_id=image_id,
                            model_version=MODEL,
                            dimension=dimension,
                            vector=rng.standard_normal(dimension)
                            .astype(np.float32)
                            .tolist(),
                        )
                    )
            engine.upsert(records)


def timed(function, repeat: int) -> list[float]:
    durations = []
    for _ in range(repeat):
        started = time.perf_counter()
        function()
        durations.append((time.perf_counter() - started) * 1000)
    return durations


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--products", type=int, default=20_000)
    parser.add_argument("--images-per-product", type=int, default=2)
    parser.add_argument("--dimension", type=int, default=512)
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--repeat", type=int, default=30)
    arguments = parser.parse_args()

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "bench.db"
        database = Database.open(path)
        populate(
            database,
            products=arguments.products,
            images=arguments.images_per_product,
            dimension=arguments.dimension,
        )
        database.close()

        database = Database.open(path)
        engine = NativeSearchEngine(database.connection, lock=database.lock)
        rng = np.random.default_rng(1)
        query = rng.standard_normal(arguments.dimension).astype(np.float32).tolist()

        def search(filters=None):
            return engine.search(
                VectorSearchRequest(
                    tenant_id=TENANT,
                    model_version=MODEL,
                    vector=query,
                    limit=arguments.limit,
                    filters=filters or {},
                )
            )

        cold = timed(search, 1)[0]
        warm = timed(search, arguments.repeat)
        filtered = timed(
            lambda: search({"category": "watches", "in_stock": True}), arguments.repeat
        )
        database.close()

    vectors = arguments.products * arguments.images_per_product
    print(
        f"{arguments.products} products, {vectors} vectors of {arguments.dimension} dims"
    )
    print(f"first search after restart: {cold:8.1f} ms")
    print(f"search, no filter   median: {statistics.median(warm):8.1f} ms")
    print(f"search, 2 filters   median: {statistics.median(filtered):8.1f} ms")


if __name__ == "__main__":
    main()
