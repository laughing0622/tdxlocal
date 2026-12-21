"""test_tushare_ref.py — 与 tushare 对拍（Q6）的单元测试。

用固定 fixture 模拟 tushare 返回，**不联网**（网络只在脚本层用）。
重点验证：单位换算正确、偏差能抓到、单边缺失能区分。
"""
import pandas as pd
import pytest

from tdxlocal_core.binary import RawDay
from tdxlocal.tushare_ref import CALIBER, compare_with_tushare
from tdxlocal.units import AssetClass


def R(date, close_raw, amount, vol=1):
    return RawDay(date=date, open=close_raw, high=close_raw, low=close_raw,
                  close=close_raw, amount=amount, volume=vol, rsv=0)


def ref_df(rows):
    """rows: [(trade_date, close, vol, amount)]"""
    return pd.DataFrame(
        [{"trade_date": d, "open": c, "high": c, "low": c, "close": c,
          "vol": v, "amount": a} for d, c, v, a in rows])


# ── 口径表（一手实测锚定）─────────────────────────────────────
def test_caliber_table_matches_measurement():
    """2026-10-21 实测：本地额 股票/ETF 与 ts 相同；转债是 ts 的 10 倍。"""
    assert CALIBER[AssetClass.STOCK] == ("daily", 1.0, 100)
    assert CALIBER[AssetClass.ETF] == ("fund_daily", 1.0, 100)
    assert CALIBER[AssetClass.CB] == ("cb_daily", 10.0, 1)


# ── 股票：本地 vol=股、ts vol=手；本地额=元、ts=千元 ─────────
def test_compare_stock_perfect_match():
    # 本地 raw_close=966, raw_vol=46,256,249 股, amount=447,085,824 元
    local = [R(20261021, 966, 447_085_824.0, 46_256_249)]
    # tushare close=9.66, vol=462,562.49 手, amount=447,085.835 千元
    ref = ref_df([("20261021", 9.66, 462_562.49, 447_085.835)])
    r = compare_with_tushare("600000", AssetClass.STOCK, local, ref)
    assert r.api == "daily"
    assert r.n_common == 1
    assert r.max_close_diff < 1e-9
    assert r.max_volume_diff < 1e-6      # 100 倍口径已对齐
    assert r.max_amount_diff < 1e-5
    assert not r.diffs


def test_compare_stock_catches_price_mismatch():
    local = [R(20261021, 966, 447_085_824.0, 46_256_249)]
    ref = ref_df([("20261021", 9.66 * 1.01, 462_562.49, 447_085.835)])
    r = compare_with_tushare("600000", AssetClass.STOCK, local, ref)
    assert r.max_close_diff > 0.001
    assert any(d.field == "close" for d in r.diffs)


def test_compare_stock_catches_volume_mismatch():
    """注入：本地 vol 少 100 倍（漏乘）⇒ 量偏差必须被抓。"""
    local = [R(20261021, 966, 447_085_824.0, 462_562)]     # 少两个零
    ref = ref_df([("20261021", 9.66, 462_562.49, 447_085.835)])
    r = compare_with_tushare("600000", AssetClass.STOCK, local, ref)
    assert r.max_volume_diff > 0.01
    assert any(d.field == "vol" for d in r.diffs)


# ── ETF ──────────────────────────────────────────────────────
def test_compare_etf_match():
    local = [R(20261021, 4185, 5_943_185_920.0, 1_415_339_315)]
    ref = ref_df([("20261021", 4.185, 14_153_393.15, 5_943_185.942)])
    r = compare_with_tushare("510300", AssetClass.ETF, local, ref)
    assert r.api == "fund_daily"
    assert r.max_close_diff < 1e-9
    assert r.max_amount_diff < 1e-5


# ── 转债：本地额是 ts 的 10 倍，须 ÷10 ──────────────────────
def test_compare_cb_amount_div_by_ten():
    """转债：本地 amount=36,366,444（10倍），ts=3,636.6443 千元 ⇒ ÷10 后应相等。"""
    local = [R(20261021, 1_343_450, 36_366_444.0, 27_069)]
    ref = ref_df([("20261021", 134.345, 27_069.0, 3_636.6443)])
    r = compare_with_tushare("113066", AssetClass.CB, local, ref)
    assert r.api == "cb_daily"
    assert r.max_close_diff < 1e-9
    assert r.max_volume_diff < 1e-6
    assert r.max_amount_diff < 1e-5


def test_compare_cb_without_div10_would_fail():
    """反证：若不除 10（模拟口径未对齐），必须报 9.0 倍偏差。"""
    local = [R(20261021, 1_343_450, 36_366_444.0, 27_069)]
    ref = ref_df([("20261021", 134.345, 27_069.0, 3_636.6443)])
    r = compare_with_tushare("113066", AssetClass.CB, local, ref, amt_tol=0.01)
    # 正确实现下应通过；这里验证「若本地额故意 ×10 再 ×10」会失败
    local_bad = [R(20261021, 1_343_450, 36_366_444.0 * 10, 27_069)]
    r2 = compare_with_tushare("113066", AssetClass.CB, local_bad, ref)
    assert r2.max_amount_diff > 9.0


# ── 单边缺失 ───────────────────────────────────────────────────
def test_compare_counts_one_sided_dates():
    local = [R(20261020, 966, 1e8, 1e6), R(20261021, 966, 1e8, 1e6)]
    ref = ref_df([("20261021", 9.66, 1e4, 1e5)])
    r = compare_with_tushare("600000", AssetClass.STOCK, local, ref)
    assert r.n_common == 1
    assert r.n_local_only == 1


def test_compare_index_is_not_compared():
    local = [R(20261021, 269471, 0.0)]
    ref = ref_df([("20261021", 2694.7132, 25775875.6, 172958.6)])
    r = compare_with_tushare("399006", AssetClass.INDEX, local, ref)
    assert r.n_common == 0
