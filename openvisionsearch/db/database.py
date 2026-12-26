"""One shared SQLite connection, guarded by one process-wide lock.

FastAPI runs synchronous handlers on a thread pool and catalogue sync runs on a
worker thread, so several threads touch the same connection. A sqlite3
connection has a single transaction state: without a lock, one thread's write
could silently join another thread's open transaction. Every unit of work
therefore holds :attr:`Database.lock`, which the native search engine shares.
See ADR 0008.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import RLock

from openvisionsearch.db.connection import connect, transaction
from openvisionsearch.db.migrator import migrate


class Database:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection
        # Re-entrant, so a service holding the lock can call the engine, which
        # takes it again.
        self.lock = RLock()

    @classmethod
    def open(cls, database_path: Path) -> Database:
        """Connect and bring the schema up to date."""
        connection = connect(database_path)
        migrate(connection)
        return cls(connection)

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        """Hold the lock for reads that must see one consistent state."""
        with self.lock:
            yield self.connection

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """Hold the lock inside an IMMEDIATE transaction."""
        with self.lock, transaction(self.connection):
            yield self.connection

    def close(self) -> None:
        with self.lock:
            self.connection.close()
