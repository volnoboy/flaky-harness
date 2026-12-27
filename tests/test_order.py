"""Flaky because of order: the second test needs what the first one leaves behind."""

cache = {}


def test_fills_cache():
    cache["user"] = "ada"
    assert cache


def test_reads_cache():
    assert cache.get("user") == "ada", "cache is empty"
