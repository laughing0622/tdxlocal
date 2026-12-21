"""test_ts2.py — fund_daily / cb_daily / index_daily / trade_cal。"""
from pathlib import Path

import pytest

from tdxlocal_core.ts import TSReader

VIP = Path(r"D:\ProgramFiles\tdx\vipdoc")
HAS_REAL = VIP.is_dir()


def _reader():
    return TSReader()


# ── fund_daily ────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_fund_daily_columns():
    r = _reader()
    rows = r.fund_daily(ts_code="510300.SH", start_date="20261015", end_date="20261021")
    assert rows
    assert set(rows[0]) == {
        "ts_code", "trade_date", "pre_close", "open", "high", "low",
        "close", "change", "pct_chg", "vol", "amount"}


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_fund_daily_desc():
    r = _reader()
    rows = r.fund_daily(ts_code="510300.SH", start_date="20261010", end_date="20261021")
    ds = [x["trade_date"] for x in rows]
    assert ds == sorted(ds, reverse=True)


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_fund_daily_units():
    """ETF: vol=手 => amount*1000/(vol*100*close) ≈ 1。"""
    r = _reader()
    x = r.fund_daily(ts_code="510300.SH", trade_date="20261021")[0]
    implied = x["amount"] * 1000 / (x["vol"] * 100 * x["close"])
    assert 0.9 < implied < 1.1, f"{implied}"


# ── cb_daily ──────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_cb_daily_columns():
    r = _reader()
    rows = r.cb_daily(ts_code="113066.SH", start_date="20261015", end_date="20261021")
    assert rows
    assert set(rows[0]) == {
        "ts_code", "trade_date", "pre_close", "open", "high", "low",
        "close", "change", "pct_chg", "vol", "amount"}


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_cb_daily_units():
    """转债实测: vol=手(bars张/10), amount=raw/10000 千元。"""
    r = _reader()
    x = r.cb_daily(ts_code="113066.SH", trade_date="20261021")[0]
    # 恒等式: amount*10000 ≈ vol*10*close （vol 手, 1手=10张, 价 元/张）
    implied = x["amount"] * 10000 / (x["vol"] * 10 * x["close"])
    assert 0.9 < implied < 1.1, f"{implied}"


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_cb_daily_price_scale():
    """转债价 100 元量级（face 100）。"""
    r = _reader()
    x = r.cb_daily(ts_code="113066.SH", trade_date="20261021")[0]
    assert 50 < x["close"] < 500


# ── index_daily ───────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_index_daily_sh():
    r = _reader()
    rows = r.index_daily(ts_code="000001.SH", start_date="20261015", end_date="20261021")
    assert rows
    x = rows[0]
    assert set(x) == {"ts_code", "trade_date", "close", "open", "high",
                      "low", "pre_close", "change", "pct_chg", "vol", "amount"}
    assert 2000 < x["close"] < 6000          # 上证指数量级
    assert x["vol"] is not None and x["amount"] is not None


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_index_daily_sz_vol_none():
    """深市指数量额口径非固定倍率 => None（不造假）。"""
    r = _reader()
    rows = r.index_daily(ts_code="399001.SZ", start_date="20261015", end_date="20261021")
    assert rows
    assert rows[0]["vol"] is None
    assert rows[0]["amount"] is None
    assert rows[0]["close"] > 8000            # 深证成指量级


# ── trade_cal ─────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_trade_cal_open_days():
    r = _reader()
    rows = r.trade_cal(start_date="20261012", end_date="20261018")
    assert rows
    assert all(x["is_open"] == 1 for x in rows)
    ds = [x["cal_date"] for x in rows]
    assert ds == sorted(ds, reverse=True)


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_trade_cal_no_weekend():
    """20261017=周六 20261018=周日，本地日历不该出现。"""
    r = _reader()
    rows = r.trade_cal(start_date="20261012", end_date="20261018")
    ds = {x["cal_date"] for x in rows}
    assert "20261017" not in ds
    assert "20261018" not in ds


# ── market routing regression ─────────────────────────────
def test_200011_is_sz_not_sh():
    """200xxx 是深 B。qmt_full_code 实测 200011->.SZ（回归测试）。"""
    from tdxlocal_core.ts import to_ts_code
    assert to_ts_code("200011") == "200011.SZ"

