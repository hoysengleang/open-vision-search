# 0008: One SQLite connection behind one lock, and in-process sync jobs

**Status:** Accepted · 2026-12-15 · Resolves the Section 26 "background-job strategy" question

## Context

The `/v1` API, the native search engine, and catalogue sync all read and write
the same SQLite database. FastAPI runs synchronous handlers on a thread pool,
and sync has to run in the background, so several threads touch the data at
once.

A `sqlite3.Connection` has one transaction state. If two threads share it
without coordination, a write on one thread silently joins a transaction the
other thread opened, and a rollback on either undoes both. Separate connections
per thread avoid that, but the native engine's in-memory vector cache would then
miss writes made through other connections.

Section 9 suggests a separate worker process. Section 17 allows a single process
while SQLite job claiming across processes isn't proven safe.

## Decision

- `openvisionsearch/db/database.py` holds one connection and one re-entrant lock. Every unit
  of work, read or write, holds the lock. The native engine is built with the
  same lock, so its writes and cache invalidation are atomic with the service
  writes around them.
- Embedding (the slow part) happens outside the lock. A product's rows and
  vectors are then written in one short transaction.
- Sync jobs are rows in the `jobs` table, executed by a single worker thread
  (`openvisionsearch/services/job_runner.py`) inside the API process. At startup, jobs a
  previous process left `queued` or `running` are marked `failed` with a message
  asking for a new sync.

## Consequences

- One API process per database. Running several replicas against one SQLite
  file is not supported yet.
- Database work is serialised. Each unit is short (a lookup, or one product's
  write), and searches spend most of their time in the model, outside the lock.
  If profiling shows contention, the next step is read-only connections for
  search, with cache invalidation through `PRAGMA data_version`.
- A restart loses queued work, but never silently: the job says what happened.
- Moving to a separate worker process later needs only a job-claiming query and
  a cross-process cache invalidation signal. The service code doesn't change.
