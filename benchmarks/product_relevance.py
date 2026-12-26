"""Measure /v1 search quality on real photos, through the real code path.

    python benchmarks/product_relevance.py
    IMAGE_FRAMING=pad TEXT_MATCH_WEIGHT=0 python benchmarks/product_relevance.py

Syncs the bundled demo catalogue into a temporary database with the configured model,
then searches with every photo in benchmarks/product_queries/. A result counts
as correct when its product id starts with one of the photo's labelled
prefixes, e.g. any TEAPOT-* product for a teapot photo.

Settings come from the environment, so the second command above measures the
old defaults. Compare two configurations on this same set before changing a
default; a handful of hand-picked searches is not evidence.

Reports:
  R@1   the first result is the right kind of product
  R@4   at least one of the first four is
  P@4   the share of the first four that are
  MRR   1 / rank of the first right result, averaged
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from openvisionsearch.connectors import ConnectorFactory  # noqa: E402
from openvisionsearch.core.config import Settings  # noqa: E402
from openvisionsearch.db.database import Database  # noqa: E402
from openvisionsearch.embedding.manager import EmbeddingManager  # noqa: E402
from openvisionsearch.embedding.registry import get_embedding_registry  # noqa: E402
from openvisionsearch.search_engines import NativeSearchEngine  # noqa: E402
from openvisionsearch.services.catalogue_service import CatalogueService  # noqa: E402
from openvisionsearch.services.catalogue_sync_service import CatalogueSyncService  # noqa: E402
from openvisionsearch.services.image_loader import ImageLoader  # noqa: E402
from openvisionsearch.services.job_runner import InlineJobRunner  # noqa: E402
from openvisionsearch.services.product_search_service import (  # noqa: E402
    ProductFilters,
    ProductSearchService,
)

QUERIES = REPO / "benchmarks" / "product_queries"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--catalogue",
        type=Path,
        default=REPO / "openvisionsearch" / "demo" / "catalogue",
    )
    arguments = parser.parse_args()
    labels = json.loads((QUERIES / "labels.json").read_text())

    with tempfile.TemporaryDirectory() as directory:
        settings = Settings(
            APP_DATA_DIR=directory, SOURCE_ROOT=arguments.catalogue.parent
        )
        database = Database.open(Path(directory) / "app.db")
        engine = NativeSearchEngine(database.connection, lock=database.lock)
        loader = ImageLoader(settings=settings)
        manager = EmbeddingManager(settings=settings, registry=get_embedding_registry())
        factory = ConnectorFactory(source_root=settings.source_root, image_loader=loader)
        sync = CatalogueSyncService(
            database=database,
            search_engine=engine,
            embedding_manager=manager,
            connector_factory=factory,
            image_loader=loader,
        )
        catalogue = CatalogueService(
            database=database,
            connector_factory=factory,
            image_loader=loader,
            sync_service=sync,
            job_runner=InlineJobRunner(),
        )
        search = ProductSearchService(
            settings=settings,
            database=database,
            search_engine=engine,
            embedding_manager=manager,
            image_loader=loader,
            catalogue_service=catalogue,
        )

        tenant, _ = catalogue.create_tenant(name="Benchmark")
        source = catalogue.create_source(
            tenant.id,
            source_type="local_manifest",
            name="Catalogue",
            config={"path": arguments.catalogue.name},
        )
        started = time.perf_counter()
        job = catalogue.request_sync(tenant.id, source.id)
        sync_seconds = time.perf_counter() - started
        if job.status.value != "succeeded":
            raise SystemExit(f"Sync failed: {job.error}")

        # Rank the whole catalogue, so MRR sees the first right answer wherever it is.
        everything = catalogue.list_products(tenant.id, limit=1, offset=0)[1]
        hits_at_1 = hits_at_4 = precision_at_4 = reciprocal_ranks = 0.0
        latencies = []
        for label in labels:
            outcome = search.search_image(
                tenant.id,
                image_bytes=(QUERIES / label["file"]).read_bytes(),
                limit=min(everything, settings.max_top_k),
                filters=ProductFilters(),
            )
            latencies.append(outcome.took_ms)
            correct = [
                any(r.product.external_id.startswith(p) for p in label["relevant"])
                for r in outcome.results
            ]
            hits_at_1 += correct[0]
            hits_at_4 += any(correct[:4])
            precision_at_4 += sum(correct[:4]) / 4
            reciprocal_ranks += next(
                (1 / rank for rank, ok in enumerate(correct, start=1) if ok), 0.0
            )
        loader.close()
        database.close()

    count = len(labels)
    print(f"model {manager.default_model_version()}")
    print(f"TEXT_MATCH_WEIGHT={settings.text_match_weight}")
    print(f"synced {job.progress['products_seen']} products in {sync_seconds:.1f}s")
    print(
        f"{count} queries  R@1 {hits_at_1 / count:.2f}  R@4 {hits_at_4 / count:.2f}  "
        f"P@4 {precision_at_4 / count:.2f}  MRR {reciprocal_ranks / count:.3f}  "
        f"median search {statistics.median(latencies):.0f} ms"
    )


if __name__ == "__main__":
    main()
