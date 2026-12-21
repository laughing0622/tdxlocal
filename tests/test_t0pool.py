# -*- coding: utf-8 -*-
"""test_t0pool.py — T+0 制度口径判定（用户 2026-10-28 拍板：严格按制度）。

三条铁律：
1. 正例必须命中（跨境/实物黄金/商品期货/货币/债券）；
2. **陷阱代码必须排除**（黄金股票、有色股票、创业板等名称像但制度 T+1）；
3. 深市 159 段未列入白名单的一律 None（宁可漏，不混入错口径）。
"""
from __future__ import annotations

import pytest

from tdxlocal_core.t0pool import (T0_EXPLICIT, T0_RULES, T0_TRAPS, classify_t0,
                             is_t0, iter_symbols, pool_from_codes,
                             resolve_pool)


# ── 正例：制度 T+0 ─────────────────────────────────────────
@pytest.mark.parametrize("market,code,label", [
    # 沪市：代码段白名单
    ("sh", "110001", "可转债"),
    ("sh", "110059", "可转债"),
    ("sh", "111000", "可转债"),
    ("sh", "113050", "可转债"),
    ("sh", "132001", "公司债"),
    ("sh", "120001", "公司债"),
    ("sh", "511010", "货币ETF"),      # 国债ETF
    ("sh", "511990", "货币ETF"),      # 华宝添益
    ("sh", "513100", "跨境ETF"),      # 纳指ETF
    ("sh", "513500", "跨境ETF"),      # 标普500
    ("sh", "518880", "黄金ETF"),
    ("sh", "518600", "黄金ETF"),
    # 深市：显式白名单
    ("sz", "123001", "深市债券"),
    ("sz", "128001", "深市债券"),
    ("sz", "159920", "跨境ETF"),      # 恒生ETF
    ("sz", "159941", "跨境ETF"),      # 纳指ETF
    ("sz", "159001", "货币ETF"),
    ("sz", "159934", "黄金ETF"),
    ("sz", "159980", "商品ETF"),
    ("sz", "159985", "商品ETF"),      # 豆粕ETF
    ("sz", "159972", "债券ETF"),      # 5年地债
])
def test_t0_included(market, code, label):
    assert classify_t0(market, code) == label
    assert is_t0(market, code)


# ── 反例：制度 T+1，必须排除 ────────────────────────────────
@pytest.mark.parametrize("market,code", [
    # 股票
    ("sh", "600000"), ("sh", "601398"), ("sh", "603288"), ("sh", "605588"),
    ("sh", "688981"),
    ("sz", "000001"), ("sz", "001979"), ("sz", "002594"), ("sz", "003816"),
    ("sz", "300750"), ("sz", "301001"),
    ("bj", "430047"),
    # 股票型 / 宽基 ETF（沪市段级排除）
    ("sh", "510300"), ("sh", "510050"), ("sh", "512880"), ("sh", "515000"),
    ("sh", "516160"), ("sh", "560010"), ("sh", "561300"), ("sh", "562500"),
    ("sh", "563300"), ("sh", "588000"),
    # 深市 159 段股票型（白名单外 → 默认 T+1）
    ("sz", "159915"), ("sz", "159919"), ("sz", "159949"), ("sz", "159995"),
    ("sz", "159901"), ("sz", "159928"), ("sz", "159929"),
    # 其它
    ("sh", "501050"), ("sh", "508000"), ("sh", "580000"),
])
def test_t1_excluded(market, code):
    assert classify_t0(market, code) is None
    assert not is_t0(market, code)


@pytest.mark.parametrize("market,code", sorted(T0_TRAPS))
def test_traps_excluded(market, code):
    """名称像 T+0 但制度 T+1 的陷阱代码必须全部排除。

    这批是「黄金股票 / 有色股票 / 创业板」——用关键词匹配会误纳，
    所以规则必须是白名单而非关键词。
    """
    assert classify_t0(market, code) is None, T0_TRAPS[(market, code)]


def test_traps_not_in_explicit_whitelist():
    """陷阱代码不能同时出现在白名单里（自相矛盾检查）。"""
    overlap = set(T0_TRAPS) & set(T0_EXPLICIT)
    assert not overlap, f"白名单与陷阱表冲突: {overlap}"


def test_market_scoping():
    """同代码在错的市场不成立。"""
    assert classify_t0("sh", "511010") == "货币ETF"
    assert classify_t0("sz", "511010") is None       # 深市无 511 段
    assert classify_t0("sz", "120001") == "深市债券"
    assert classify_t0("sh", "129999") is None


def test_sz_159_default_is_t1():
    """深市 159 段里未列入白名单的必须是 None —— 这是口径安全的底线。"""
    unlisted = [c for c in ("159915", "159919", "159949", "159995",
                            "159000", "159123", "159777", "159888")
                if c not in {k[1] for k in T0_EXPLICIT}]
    assert unlisted, "测试样本恰好都在白名单里，样本失效"
    for c in unlisted:
        assert classify_t0("sz", c) is None, f"{c} 未白名单却判成 T+0"


def test_whitelist_labels_are_known():
    """白名单标签必须是受控词表之一，防止拼写漂移。"""
    allowed = {"跨境ETF", "黄金ETF", "商品ETF", "货币ETF", "债券ETF"}
    for key, label in T0_EXPLICIT.items():
        assert label in allowed, f"{key} 标签非法: {label}"
        assert key[0] in ("sh", "sz")
        assert len(key[1]) == 6 and key[1].isdigit(), f"{key} 代码格式非法"
    assert len(T0_EXPLICIT) == len(set(T0_EXPLICIT)), "白名单有重复键"


def test_pool_from_codes_dedup_and_order():
    codes = [("sh", "600000"), ("sh", "110001"), ("sz", "123001"),
             ("sh", "110001"), ("sh", "510300"), ("sz", "159920")]
    pool = pool_from_codes(codes)
    assert [s.symbol for s in pool] == ["110001.SH", "123001.SZ", "159920.SZ"]
    assert pool[0].market_num == 1
    assert pool[1].market_num == 0
    assert pool[0].category == "可转债"


def test_iter_symbols_format():
    pool = pool_from_codes([("sh", "110001"), ("sz", "123001")])
    assert list(iter_symbols(pool)) == ["110001.SH", "123001.SZ"]


def test_rules_are_prefix_whitelist():
    """沪市规则必须是白名单前缀；深市除 12 段外禁止用前缀（必须逐个列名）。"""
    for label, markets, prefixes in T0_RULES:
        assert prefixes, f"{label} 规则不能为空前缀"
        if markets == ("sz",) and label != "深市债券":
            pytest.fail(f"深市 {label} 不允许用前缀规则，必须逐个列入 T0_EXPLICIT")
        for p in prefixes:
            assert len(p) >= 2, f"{label} 前缀 {p!r} 过短"


def test_resolve_pool_reads_vipdoc(tmp_path):
    for mk, code in (("sh", "110001"), ("sh", "600000"),
                     ("sz", "123001"), ("sh", "510300"),
                     ("sz", "159920"), ("sz", "159915")):
        d = tmp_path / mk / "lday"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{mk}{code}.day").write_bytes(b"\0" * 32)
    pool = resolve_pool(vipdoc=tmp_path, live=False)
    assert {s.symbol for s in pool} == {"110001.SH", "123001.SZ", "159920.SZ"}


def test_resolve_pool_missing_vipdoc_returns_empty(tmp_path):
    assert resolve_pool(vipdoc=tmp_path / "nope", live=False) == []
