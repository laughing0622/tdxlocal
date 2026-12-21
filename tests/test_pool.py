# -*- coding: utf-8 -*-
"""test_pool.py — 服务器治理：测速排序、黑名单、限流（全离线）。"""
from __future__ import annotations

import time

from tdxlocal.pool import HostPool, RateLimiter


# ── 测速排序 ─────────────────────────────────────────────────
def test_rank_orders_by_latency_and_puts_failures_last():
    lat = {("a", 1): 0.5, ("b", 2): 0.1, ("c", 3): None}
    pool = HostPool(hosts=list(lat), probe=lambda h, t: lat[h])
    assert pool.rank(force=True) == [("b", 2), ("a", 1), ("c", 3)]


def test_rank_is_cached_within_ttl():
    calls = []

    def probe(h, t):
        calls.append(h)
        return 0.01

    pool = HostPool(hosts=[("a", 1), ("b", 2)], probe=probe, rank_ttl=60)
    pool.rank()
    n = len(calls)
    pool.rank()                      # 命中缓存，不再探
    assert len(calls) == n
    pool.rank(force=True)            # 强制重探
    assert len(calls) == n * 2


# ── 黑名单 ───────────────────────────────────────────────────
def test_blacklist_blocks_and_expires():
    pool = HostPool(hosts=[("a", 1)], black_ttl=10)
    pool.mark_bad(("a", 1))
    assert pool.is_bad(("a", 1))
    # TTL 之后自动失效
    assert not pool.is_bad(("a", 1), now=time.monotonic() + 11)


def test_usable_skips_blacklisted():
    pool = HostPool(hosts=[("a", 1), ("b", 2)], probe=lambda h, t: 0.01)
    pool.mark_bad(("a", 1))
    assert pool.usable() == [("b", 2)]


def test_usable_falls_back_when_everything_blacklisted():
    """全被拉黑时退回全量，避免自锁（否则永远连不上）。"""
    pool = HostPool(hosts=[("a", 1)], probe=lambda h, t: 0.01)
    pool.mark_bad(("a", 1))
    assert pool.usable() == [("a", 1)]


def test_blacklist_persistence_roundtrip(tmp_path):
    st = tmp_path / "bad.json"
    p1 = HostPool(hosts=[("a", 1)], state_path=st)
    p1.mark_bad(("a", 1))
    assert st.is_file()
    p2 = HostPool(hosts=[("a", 1)], state_path=st)
    assert p2.is_bad(("a", 1))       # 重启后仍记得（半衰期内）


def test_corrupt_state_file_ignored(tmp_path):
    st = tmp_path / "bad.json"
    st.write_text("{not json", encoding="utf-8")
    pool = HostPool(hosts=[("a", 1)], state_path=st)
    assert pool.blacklisted() == []


# ── 限流 ─────────────────────────────────────────────────────
def test_rate_limiter_min_interval():
    lim = RateLimiter(min_interval=0.05)
    t0 = time.monotonic()
    for _ in range(3):
        lim.acquire()
    assert time.monotonic() - t0 >= 0.09      # 3 次至少跨 2 个间隔


def test_rate_limiter_window_cap():
    lim = RateLimiter(min_interval=0.0, max_calls=2, window=0.2)
    t0 = time.monotonic()
    for _ in range(3):
        lim.acquire()
    assert time.monotonic() - t0 >= 0.19      # 第 3 次必须等窗口滚动


def test_rate_limiter_disabled_by_default():
    lim = RateLimiter(min_interval=0.0, max_calls=0)
    t0 = time.monotonic()
    for _ in range(50):
        lim.acquire()
    assert time.monotonic() - t0 < 0.2
