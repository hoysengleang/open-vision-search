"""In-process background jobs for the single-node release.

One worker thread runs jobs in submission order. Jobs are durable rows in
SQLite, so a restart loses only the in-memory queue; unfinished rows are then
failed at startup with an actionable message. See ADR 0008.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

logger = logging.getLogger(__name__)


class JobRunner:
    def __init__(self, *, max_workers: int = 1) -> None:
        # One worker: sync is CPU-bound on the embedding model, and SQLite has
        # one writer anyway, so more threads would only contend.
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="ovs-job",
        )

    def submit(self, job: Callable[[], object]) -> None:
        future = self._executor.submit(job)
        future.add_done_callback(_log_unexpected_failure)

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)


class InlineJobRunner(JobRunner):
    """Runs each job before ``submit`` returns. For tests and scripts."""

    def __init__(self) -> None:
        pass

    def submit(self, job: Callable[[], object]) -> None:
        job()

    def shutdown(self) -> None:
        pass


def _log_unexpected_failure(future) -> None:
    if future.cancelled():
        return
    exc = future.exception()
    if exc is not None:
        logger.error("Background job crashed", exc_info=exc)
