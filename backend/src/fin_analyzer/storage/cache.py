from pathlib import Path
import sqlite3
import time
from typing import Self


class Cache:
    """SQLite-backed cache with TTL support."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        if self.db_path != Path(":memory:") and not str(self.db_path).startswith(":memory:"):
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            autocommit=False,
            timeout=30.0,
        )
        self._init_db()

    def _init_db(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cache (
                    key TEXT PRIMARY KEY,
                    data BLOB,
                    expires_at REAL
                )
                """
            )

    def get_with_expiry(self, key: str) -> tuple[bytes | None, bool]:
        """Return ``(data, expired)`` without deleting expired rows.

        Lets callers serve stale data when a refresh fails (e.g. a price source is down).
        """
        cursor = self._conn.cursor()
        cursor.execute("SELECT data, expires_at FROM cache WHERE key = ?", (key,))
        row = cursor.fetchone()
        self._conn.commit()
        if row is None:
            return None, False
        data, expires_at = row
        return data, expires_at is not None and expires_at <= time.time()

    def get(self, key: str) -> bytes | None:
        """Retrieve cached bytes by key if unexpired.

        Returns bytes if entry exists and expires_at > time.time().
        If expired or missing, returns None. If expired, deletes the row.
        """
        now = time.time()
        cursor = self._conn.cursor()
        cursor.execute("SELECT data, expires_at FROM cache WHERE key = ?", (key,))
        row = cursor.fetchone()
        # With autocommit=False the SELECT opens a transaction; end it so this
        # connection does not keep holding a lock that blocks other writers.
        self._conn.commit()
        if row is None:
            return None

        data, expires_at = row
        if expires_at is not None and expires_at <= now:
            with self._conn:
                self._conn.execute("DELETE FROM cache WHERE key = ?", (key,))
            return None

        return data

    def put(self, key: str, data: bytes, ttl_days: int) -> None:
        """Store or replace key in cache with TTL in days.

        Computes expires_at = time.time() + ttl_days * 86400.0.
        Handles ttl_days <= 0 appropriately (immediate expiration).
        """
        now = time.time()
        expires_at = now + float(ttl_days) * 86400.0
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO cache (key, data, expires_at) VALUES (?, ?, ?)",
                (key, data, expires_at),
            )

    def close(self) -> None:
        """Close SQLite connection."""
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.close()
