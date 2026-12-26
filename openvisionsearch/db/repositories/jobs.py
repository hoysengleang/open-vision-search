from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Optional

from openvisionsearch.db.repositories._mapping import from_iso, from_json, to_iso, to_json
from openvisionsearch.db.repositories._scoped import TenantScopedRepository
from openvisionsearch.models import Job, JobStatus, JobType

UNFINISHED_STATUSES = (JobStatus.QUEUED.value, JobStatus.RUNNING.value)


class JobRepository(TenantScopedRepository):
    def create(self, job: Job) -> Job:
        self._require_same_tenant(job.tenant_id)
        self.connection.execute(
            "INSERT INTO jobs"
            " (id, tenant_id, source_id, type, status, progress, error,"
            "  created_at, started_at, finished_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                job.id,
                self.tenant_id,
                job.source_id,
                job.type.value,
                job.status.value,
                to_json(job.progress),
                job.error,
                to_iso(job.created_at),
                to_iso(job.started_at),
                to_iso(job.finished_at),
            ),
        )
        return job

    def get(self, job_id: str) -> Optional[Job]:
        row = self.connection.execute(
            "SELECT * FROM jobs WHERE id = ? AND tenant_id = ?",
            (job_id, self.tenant_id),
        ).fetchone()
        return None if row is None else self._to_job(row)

    def unfinished_for_source(self, source_id: str) -> Optional[Job]:
        """The queued or running job for a source, if one exists."""
        row = self.connection.execute(
            "SELECT * FROM jobs WHERE tenant_id = ? AND source_id = ?"
            " AND status IN (?, ?) ORDER BY created_at DESC LIMIT 1",
            (self.tenant_id, source_id, *UNFINISHED_STATUSES),
        ).fetchone()
        return None if row is None else self._to_job(row)

    def latest_for_source(self, source_id: str) -> Optional[Job]:
        row = self.connection.execute(
            "SELECT * FROM jobs WHERE tenant_id = ? AND source_id = ?"
            " ORDER BY created_at DESC, id DESC LIMIT 1",
            (self.tenant_id, source_id),
        ).fetchone()
        return None if row is None else self._to_job(row)

    def mark_running(self, job_id: str) -> None:
        self.connection.execute(
            "UPDATE jobs SET status = ?, started_at = ? WHERE id = ? AND tenant_id = ?",
            (
                JobStatus.RUNNING.value,
                to_iso(datetime.now(timezone.utc)),
                job_id,
                self.tenant_id,
            ),
        )

    def update_progress(self, job_id: str, progress: dict) -> None:
        self.connection.execute(
            "UPDATE jobs SET progress = ? WHERE id = ? AND tenant_id = ?",
            (to_json(progress), job_id, self.tenant_id),
        )

    def finish(
        self,
        job_id: str,
        *,
        status: JobStatus,
        progress: dict,
        error: Optional[str] = None,
    ) -> None:
        self.connection.execute(
            "UPDATE jobs SET status = ?, progress = ?, error = ?, finished_at = ?"
            " WHERE id = ? AND tenant_id = ?",
            (
                status.value,
                to_json(progress),
                error,
                to_iso(datetime.now(timezone.utc)),
                job_id,
                self.tenant_id,
            ),
        )

    def fail_unfinished(self, *, error: str) -> int:
        """Fail jobs a previous process left queued or running.

        The in-process worker loses its queue on restart, so a job still marked
        unfinished at startup will never complete on its own.
        """
        cursor = self.connection.execute(
            "UPDATE jobs SET status = ?, error = ?, finished_at = ?"
            " WHERE tenant_id = ? AND status IN (?, ?)",
            (
                JobStatus.FAILED.value,
                error,
                to_iso(datetime.now(timezone.utc)),
                self.tenant_id,
                *UNFINISHED_STATUSES,
            ),
        )
        return cursor.rowcount

    def _to_job(self, row: sqlite3.Row) -> Job:
        return Job(
            id=row["id"],
            tenant_id=row["tenant_id"],
            source_id=row["source_id"],
            type=JobType(row["type"]),
            status=JobStatus(row["status"]),
            progress=from_json(row["progress"]),
            error=row["error"],
            created_at=from_iso(row["created_at"]),
            started_at=from_iso(row["started_at"]),
            finished_at=from_iso(row["finished_at"]),
        )
