"""test_units.py — 价格倍率与成交量单位（R2）。

每个用例都是「故意构造真值 → 断言换算正确」，
并在末尾三例验证「错误换算必须被 Q1 抓到」。
"""
import pytest

from tdxlocal_core.binary import RawDay
from tdxlocal.units import (
    AssetClass, UnitError, classify, convert_day, price_divisor, volume_scale,
)


# ── classify ─────────────────────────────────────────────────────
@pytest.mark.parametrize("code,market,expect", [
    ("600000", "sh", AssetClass.STOCK),
    ("000001", "sz", AssetClass.STOCK),      # 深市 000001 = 平安银行
    ("000001", "sh", AssetClass.INDEX),      # 沪市 000001 = 上证指数
    ("300750", "sz", AssetClass.STOCK),
    ("688235", "sh", AssetClass.STOCK),
    ("510300", "sh", AssetClass.ETF),
    ("159562", "sz", AssetClass.ETF),
    ("588230", "sh", AssetClass.ETF),        # 科创 ETF
    ("501001", "sh", AssetClass.ETF),
    ("113066", "sh", AssetClass.CB),
    ("127047", "sz", AssetClass.CB),
    ("123114", "sz", AssetClass.CB),
    ("399006", "sz", AssetClass.INDEX),
    ("880015", "sh", AssetClass.INDEX),
])
def test_classify(code, market, expect):
    assert classify(code, market) is expect


def test_classify_unknown_raises():
    """未知代码段必须抛错，不得静默按股票处理（R2.5）。"""
    with pytest.raises(UnitError):
        classify("777777", "sh")


def test_classify_bad_length_raises():
    with pytest.raises(UnitError):
        classify("60000", "sh")


# ── 倍率表 ────────────────────────────────────────────────────────
def test_price_divisor_three_tiers():
    """三档必须是 100/1000/10000，绝不统一。"""
    assert price_divisor(AssetClass.STOCK) == 100
    assert price_divisor(AssetClass.ETF) == 1000
    assert price_divisor(AssetClass.CB) == 10000


def test_volume_scale_cb_is_ten():
    """可转债「手」→「张」必须 ×10。"""
    assert volume_scale(AssetClass.CB) == 10
    assert volume_scale(AssetClass.STOCK) == 1
    assert volume_scale(AssetClass.ETF) == 1
    assert volume_scale(AssetClass.INDEX) is None


# ── 真值锚定：用实测数（2026-10-21）───────────────────────────
def _raw(date, o, h, l, c, amt, vol):
    return RawDay(date=date, open=o, high=h, low=l, close=c,
                  amount=amt, volume=vol, rsv=0)


def test_convert_stock_600000():
    """600000: raw_close=966 → 9.66 元；vol 原样（股）。"""
    raw = _raw(20261021, 972, 976, 961, 966, 447_085_824.0, 46_256_249)
    c = convert_day(raw, AssetClass.STOCK)
    assert c.close == pytest.approx(9.66)
    assert c.open == pytest.approx(9.72)
    assert c.volume == 46_256_249          # 股，不缩放
    assert c.amount == pytest.approx(447_085_824.0)


def test_convert_etf_510300():
    """510300: raw_close=4185 → 4.185 元/份（÷1000，不是 ÷100）。"""
    raw = _raw(20261021, 4234, 4237, 4170, 4185, 5_943_185_920.0, 1_415_339_315)
    c = convert_day(raw, AssetClass.ETF)
    assert c.close == pytest.approx(4.185)
    assert c.volume == 1_415_339_315       # 份，不缩放


def test_convert_cb_113066():
    """113066: raw_close=1343450 → 134.345 元/张（÷10000）；vol 手→张 ×10。"""
    raw = _raw(20261021, 1338000, 1348570, 1337990, 1343450,
               36_366_444.0, 27_069)
    c = convert_day(raw, AssetClass.CB)
    assert c.close == pytest.approx(134.345)
    assert c.volume == 270_690             # 27,069 手 × 10 = 270,690 张
    # 自洽：amount / volume(张) 应 ≈ close
    assert c.amount / c.volume == pytest.approx(134.345, rel=0.01)


def test_convert_index_passthrough():
    """指数价格 ÷100；量额**原值透传**（可信度由调用方按市场判断）。

    2026-10-22 对拍结论：沪市指数量额可信（vol 1:1、amount=元）；
    深市指数量额口径与成分股统计相关（比值 3.1~7.1 波动），不采信。
    convert_day 无市场参数，故统一透传，由 ts.py 按市场输出。
    """
    raw = _raw(20261021, 274684, 276681, 268271, 269471,
               399_853_617_152.0, 154_598_959)
    c = convert_day(raw, AssetClass.INDEX)
    assert c.close == pytest.approx(2694.71)
    assert c.volume == 154_598_959          # 原值透传
    assert c.amount == pytest.approx(399_853_617_152.0)


# ── 反例：错误的换算必须被 Q1 抓住 ──────────────────────────────
def test_q1_catches_wrong_etf_divisor():
    """若把 ETF 也用 ÷100（最常见错误），Q1 必须 FAIL。"""
    from tdxlocal.quality import Status, q1_unit_consistency
    raw = _raw(20261021, 4234, 4237, 4170, 4185, 5_943_185_920.0, 1_415_339_315)
    # 故意用股票倍率处理 ETF
    r = q1_unit_consistency("510300", AssetClass.STOCK, [raw])
    assert r.status is Status.FAIL, "ETF 按 ÷100 处理必须被 Q1 抓到"
    assert r.n_fail >= 1


def test_q1_catches_missing_cb_volume_scale():
    """可转债量额口径丢了 ×10（F-005）⇒ Q1 必须 FAIL。

    ⚠️ F-008 语义订正：Q1 现验**原始字段口径**（隐含倍数 m=amount/(close×raw_vol)
    落类别锚点集），不再走 convert_day 的固定 scale。故注入方式从「改
    VOLUME_SCALE」改为「amount 少 ×10」——同一错误的原始层形态。
    转换器自身承诺由 test_convert_cb_113066 直接断言；消费端错误归 Q6 跨源对拍。
    """
    from tdxlocal.quality import Status, q1_unit_consistency

    raw = _raw(20261021, 1338000, 1348570, 1337990, 1343450,
               3_636_644.4, 27_069)          # 正常应为 36,366,444（m=10），此处丢 ×10 → m=1
    r = q1_unit_consistency("113066", AssetClass.CB, [raw])
    assert r.status is Status.FAIL, "转债 m=1（口径丢 ×10）必须被 Q1 抓到"


def test_q1_catches_legacy_lib_sz_bond_coefficient():
    """复现现有三个库的深市转债错误系数 volume×0.01 的数据面后果 ⇒ Q1 必须 FAIL。

    库给 raw×0.01 等价于把 22,755 手当 227.55 —— 消费端单位错。原始层的同构
    错误是 vol 被记少两个数量级（m→1000）；此处按原始层注入（F-008 订正）。
    """
    from tdxlocal.quality import Status, q1_unit_consistency

    raw = _raw(20261021, 1270100, 1285000, 1261380, 1268900,
               28_931_944.0, 227)            # 正常 vol=22,755（m=10），÷100 → m≈1000
    r = q1_unit_consistency("127047", AssetClass.CB, [raw])
    assert r.status is Status.FAIL
