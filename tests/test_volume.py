"""test_volume.py — 成交量单位切换（本项目最重要的发现）。

真实数据（2026-10-21 实测）证明：

  588000 / 513120 / 515880 等标的的 volume 字段，在**同一文件内逐日切换单位**：
     隐含倍数 ≈100 （单位=手，1手=100股）  与  ≈1（单位=股）交替出现
     实测：20261008 倍数 101.86，20261012 倍数 1.01，20261013 倍数 98.73 …

  而 510300 / 600000 全程 ≈1，转债（113066/127047）全程 ≈10。

⇒ 「一张固定倍率表」不可能正确。本模块用 amount/price 反解，天然免疫。
"""
import pytest

from tdxlocal_core.binary import RawDay
from tdxlocal.volume import detect_unit_switch, implied_volume


def R(date, close_raw, amount, vol):
    return RawDay(date=date, open=close_raw, high=close_raw, low=close_raw,
                  close=close_raw, amount=amount, volume=vol, rsv=0)


# ── 基本反解 ─────────────────────────────────────────────────────
def test_implied_volume_shares_unit():
    """600000：vol 单位是股 ⇒ 隐含倍数 ≈1。"""
    iv = implied_volume(raw_close=966, amount=447_085_824.0,
                        raw_volume=46_256_249, price_divisor=100)
    assert iv.method == "amount_implied"
    assert iv.shares == pytest.approx(46_256_249, rel=0.01)
    assert iv.unit_factor == pytest.approx(1.0, abs=0.05)


def test_implied_volume_cb_is_ten():
    """113066 转债：vol 单位是张(?) ⇒ 实测隐含倍数恒 ≈10。"""
    iv = implied_volume(raw_close=1_343_450, amount=36_366_444.0,
                        raw_volume=27_069, price_divisor=10000)
    assert iv.shares == pytest.approx(270_694, rel=0.01)
    assert iv.unit_factor == pytest.approx(10.0, rel=0.05)


def test_implied_volume_immune_to_raw_unit():
    """同一天真实股数不该随 raw_volume 的单位写法而变。"""
    amt, raw_close, div = 7_321_318_912.0, 1418, 1000
    as_lots = implied_volume(raw_close, amt, 51_233_323, div)      # 手
    as_shares = implied_volume(raw_close, amt, 5_123_332_300, div)  # 股
    assert as_lots.shares == pytest.approx(as_shares.shares, rel=1e-6)
    assert as_lots.unit_factor == pytest.approx(100.0, rel=0.05)    # 手 ⇒ ≈100
    assert as_shares.unit_factor == pytest.approx(1.0, rel=0.05)    # 股 ⇒ ≈1


def test_implied_volume_fallback_when_no_amount():
    iv = implied_volume(raw_close=1000, amount=0.0, raw_volume=1234, price_divisor=100)
    assert iv.method == "raw_fallback"
    assert iv.shares == 1234


def test_implied_volume_fallback_when_no_price():
    iv = implied_volume(raw_close=0, amount=1e6, raw_volume=1234, price_divisor=100)
    assert iv.method == "raw_fallback"


# ── 单位切换检测（真实数值复现）─────────────────────────────────
def test_detect_switch_588000_real_values():
    """复现 588000 实测：20261008 倍数 101.86（手），20261012 倍数 1.01（股）。"""
    rows = [
        R(20261008, 1537, 8_461_733_888.0, 54_050_871),
        R(20261012, 1506, 6_189_001_216.0, 4_060_176_688),
    ]
    det = detect_unit_switch(rows, price_divisor=1000)
    assert len(det) == 2
    d0, f0 = det[0]
    d1, f1 = det[1]
    assert d0 == 20261008 and f0 == pytest.approx(100.0, rel=0.1)
    assert d1 == 20261012 and f1 == pytest.approx(1.0, rel=0.1)
    # 关键结论：同一文件内单位确实切换了
    assert abs(f0 - f1) > 50


def test_detect_switch_consistent_symbol_has_no_jump():
    """510300 全程股单位 ⇒ 两天倍数都 ≈1，无切换。"""
    rows = [
        R(20261020, 4220, 4_460_249_600.0, 1_057_740_300),
        R(20261021, 4185, 5_943_185_920.0, 1_415_339_315),
    ]
    det = detect_unit_switch(rows, price_divisor=1000)
    factors = [f for _, f in det]
    assert all(f == pytest.approx(1.0, rel=0.1) for f in factors)


def test_detect_switch_cb_is_always_ten():
    """转债两天倍数都 ≈10，无切换。"""
    rows = [
        R(20261020, 1_341_530, 67_968_536.0, 50_850),
        R(20261021, 1_343_450, 36_366_444.0, 27_069),
    ]
    det = detect_unit_switch(rows, price_divisor=10000)
    factors = [f for _, f in det]
    assert all(f == pytest.approx(10.0, rel=0.1) for f in factors)
