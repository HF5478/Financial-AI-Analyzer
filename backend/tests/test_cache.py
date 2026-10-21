from pathlib import Path
import sqlite3
import time
import pytest
from fin_analyzer.storage.cache import Cache


def test_cache_roundtrip(tmp_path: Path):
    db_file = tmp_path / "cache.sqlite"
    cache = Cache(db_file)
    try:
        cache.put("https://example.com/test", b'{"key": "value"}', ttl_days=7)
        retrieved = cache.get("https://example.com/test")
        assert retrieved == b'{"key": "value"}'
    finally:
        cache.close()


def test_cache_expired_returns_none(tmp_path: Path):
    db_file = tmp_path / "cache.sqlite"
    cache = Cache(db_file)
    try:
        cache.put("https://example.com/expired", b'{"status": "old"}', ttl_days=0)
        assert cache.get("https://example.com/expired") is None

        # Verify the expired row is deleted from the table
        conn = sqlite3.connect(str(db_file))
        cursor = conn.cursor()
        cursor.execute("SELECT count(*) FROM cache WHERE key = ?", ("https://example.com/expired",))
        count = cursor.fetchone()[0]
        conn.close()
        assert count == 0
    finally:
        cache.close()


def test_cache_auto_creates_parent_directory(tmp_path: Path):
    db_file = tmp_path / "deep" / "nested" / "dir" / "cache.sqlite"
    assert not db_file.parent.exists()
    with Cache(db_file) as cache:
        cache.put("foo", b"bar", ttl_days=1)
        assert cache.get("foo") == b"bar"
    assert db_file.exists()


def test_cache_context_manager(tmp_path: Path):
    db_file = tmp_path / "cm_cache.sqlite"
    with Cache(db_file) as cache:
        cache.put("cm_key", b"cm_val", ttl_days=1)
        assert cache.get("cm_key") == b"cm_val"


def test_cache_overwrite(tmp_path: Path):
    db_file = tmp_path / "overwrite_cache.sqlite"
    with Cache(db_file) as cache:
        cache.put("key", b"v1", ttl_days=1)
        assert cache.get("key") == b"v1"
        cache.put("key", b"v2", ttl_days=1)
        assert cache.get("key") == b"v2"
