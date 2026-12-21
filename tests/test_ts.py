"""test_ts.py — tushare 兼容接口（列名/单位/排序对齐 pro.daily 等）。"""
from pathlib import Path

import pytest

from tdxlocal_core.ts import (
    AMOUNT_TO_QIAN, VOL_PER_LOT, TSReader, _asset_kind,
    from_ts_code, to_ts_code,
)

VIP = Path(r"D:\ProgramFiles\tdx\vipdoc")
HAS_REAL = VIP.is_dir()


# ── 代码转换 ──────────────────────────────────────────────
def test_to_ts_code():
    assert to_ts_code("600000") == "600000.SH"
    assert to_ts_code("000001") == "000001.SZ"
    assert to_ts_code("920002") == "920002.BJ"
    assert to_ts_code("510300") == "510300.SH"
    assert to_ts_code("600000.SH") == "600000.SH"


def test_from_ts_code():
    assert from_ts_code("600000.SH") == "600000"
    assert from_ts_code("000001.SZ") == "000001"
    assert from_ts_code("600000") == "600000"


def test_asset_kind():
    assert _asset_kind("110059") == "cb"
    assert _asset_kind("510300") == "etf"
    assert _asset_kind("600000") == "stock"


def test_units_constants():
    assert VOL_PER_LOT["stock"] == 100
    assert VOL_PER_LOT["cb"] == 10
    assert AMOUNT_TO_QIAN == 1000.0


# ── daily ─────────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_daily_columns_match_tushare():
    """列名必须与 pro.daily 完全一致。"""
    r = TSReader()
    rows = r.daily(ts_code="600000.SH", start_date="20261015", end_date="20261021")
    assert rows
    assert set(rows[0]) == {
        "ts_code", "trade_date", "open", "high", "low", "close",
        "pre_close", "change", "pct_chg", "vol", "amount"}


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_daily_units():
    """vol 单位=手，amount 单位=千元。"""
    r = TSReader()
    row = r.daily(ts_code="600000.SH", trade_date="20261021")[0]
    # 600000 该日 volume 约 4625 万股 -> vol 约 46 万手
    assert 1000 < row["vol"] < 1e7
    # amount 约 4.47 亿元 -> 约 44.7 万千元
    assert 1e3 < row["amount"] < 1e7
    # 恒等式：amount*1000 ≈ vol*100*close
    implied = row["amount"] * 1000 / (row["vol"] * 100 * row["close"])
    assert 0.95 < implied < 1.05, f"单位不一致: {implied}"


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_daily_sorted_desc():
    """tushare 返回最新在前（倒序）。"""
    r = TSReader()
    rows = r.daily(ts_code="600000.SH", start_date="20261010", end_date="20261021")
    dates = [x["trade_date"] for x in rows]
    assert dates == sorted(dates, reverse=True)


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_daily_trade_date_filter():
    r = TSReader()
    rows = r.daily(ts_code="600000.SH", trade_date="20261021")
    assert len(rows) == 1
    assert rows[0]["trade_date"] == "20261021"


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_daily_unknown_code():
    r = TSReader()
    assert r.daily(ts_code="777777.SZ") == []


# ── adj_factor ────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_adj_factor_columns():
    r = TSReader()
    rows = r.adj_factor(ts_code="600000.SH", start_date="20261015", end_date="20261021")
    assert rows
    assert set(rows[0]) == {"ts_code", "trade_date", "adj_factor"}


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_adj_factor_latest_is_largest():
    """后复权累计因子：最新日最大（单调不减）。"""
    r = TSReader()
    rows = r.adj_factor(ts_code="600000.SH", start_date="20260101", end_date="20261021")
    rows = list(reversed(rows))            # 转升序
    vals = [x["adj_factor"] for x in rows]
    if len(vals) > 5:
        for a, bb in zip(vals, vals[1:]):
            assert bb >= a - 1e-9, "因子出现下降"


# ── stock_basic ───────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_stock_basic_columns():
    r = TSReader()
    rows = r.stock_basic()
    assert rows
    # industry 必须是**中文行业名语义**（本地无映射 ⇒ 空串），
    # 行业代码另给 industry_code —— 不许拿 X500102 冒充行业名。
    assert set(rows[0]) == {
        "ts_code", "symbol", "name", "area", "industry",
        "industry_code", "industry_name",
        "cnspell", "market", "list_date", "act_name", "act_ent_type"}
    assert rows[0]["industry"] == ""


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_stock_basic_single():
    r = TSReader()
    rows = r.stock_basic(ts_code="600000.SH")
    assert len(rows) == 1
    assert rows[0]["name"] == "浦发银行"
    assert rows[0]["symbol"] == "600000"
    assert rows[0]["cnspell"]


# ── daily_basic ───────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_daily_basic_only_gives_computable_columns():
    """TDX 算不出的列不出现（而不是填 0 骗人）。

    [2026-11-09] 换手率/股本已从 base.dbf 补齐（LTAG 闭环 4 位小数）,
    PE/PB/市值 仍无法从本地算出 ⇒ 仍不得出现。
    """
    r = TSReader()
    rows = r.daily_basic(ts_code="600000.SH", trade_date="20261021")
    assert rows
    assert "close" in rows[0]
    assert "turnover_rate" in rows[0] and rows[0]["turnover_rate"] > 0
    assert "float_share" in rows[0] and rows[0]["float_share"] > 0
    assert "pe" not in rows[0]
    assert "pb" not in rows[0]

