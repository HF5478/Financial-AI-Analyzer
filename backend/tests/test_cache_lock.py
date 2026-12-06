from fin_analyzer.storage.cache import Cache


def test_reader_does_not_block_other_writer(tmp_path):
    db = tmp_path / "c.sqlite"
    a = Cache(db)
    a.put("k", b"v", ttl_days=1)
    assert a.get("k") == b"v"  # read on connection a must not keep a lock
    b = Cache(db)
    b._conn.execute("PRAGMA busy_timeout = 100")
    b.put("k2", b"v2", ttl_days=1)  # would raise 'database is locked' before the fix
    assert a.get("k2") == b"v2"
    a.close(); b.close()
