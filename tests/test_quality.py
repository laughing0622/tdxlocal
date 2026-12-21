"""test_quality.py — 数据质量判据 Q1–Q5（R6）。

**本文件的重点不是「检查能通过」，而是「检查能抓到错」。**
每个检查至少有一条故意注入错误的反例。
"""
import pytest

from tdxlocal_core.binary import RawDay
from tdxlocal.quality import (
    Status, build_trading_calendar, q1_unit_consistency, q1b_volume_multiplier,
    q2_ohlc, q3_price_jump, q4_missing, q5_adjust_identity,
)
from tdxlocal.units import AssetClass


def R(date, o, h, l, c, amt, vol):
    return RawDay(date=date, open=o, high=h, low=l, close=c,
                  amount=amt, volume=vol, rsv=0)


def stock(date, o, h, l, c, amt, vol):
    return R(date, int(o * 100), int(h * 100), int(l * 100), int(c * 100), amt, vol)


# ── Q1 单位自洽 ───────────────────────────────────────────────────
def test_q1_passes_on_consistent_data():
    # 600000: 9.66 元, 成交量 46,256,249 股, 成交额 447,085,824
    r = q1_unit_consistency("600000", AssetClass.STOCK,
                            [stock(20261021, 9.72, 9.76, 9.61, 9.66, 447_085_824.0, 46_256_249)])
    assert r.status is Status.PASS
    assert r.n_pass == 1


def test_q1_fails_when_amount_off_by_1000x():
    """注入：成交额多三个零（m=1000，不属任何已知单位）⇒ Q1 必须 FAIL。

    ⚠️ ×100（m=100）**不再**是可抓错误：它与「vol 按手记录」数学同构（F-001
    的合法单位切换），行级证据无法区分，归 Q6 跨源对拍（见 F-008）。
    """
    bad = stock(20261021, 9.72, 9.76, 9.61, 9.66, 447_085_824.0 * 1000, 46_256_249)
    r = q1_unit_consistency("600000", AssetClass.STOCK, [bad])
    assert r.status is Status.FAIL


def test_q1_catches_stock_multiplier_10():
    """注入：股票 m≈10（如 amount×10）⇒ 不在股票口径集 {≈1,≈100} ⇒ FAIL。"""
    bad = stock(20261021, 9.72, 9.76, 9.61, 9.66, 447_085_824.0 * 10, 46_256_249)
    r = q1_unit_consistency("600000", AssetClass.STOCK, [bad])
    assert r.status is Status.FAIL
    assert "隐含倍数" in r.samples[0]


def test_q1_catches_cb_multiplier_1():
    """注入：转债 m≈1（amount 丢了 ×10 口径，见 F-005）⇒ FAIL。"""
    # 113066 真实行：raw_close=1343450, vol=27069, 正常 amount=36,366,444 (m=10)
    bad = R(20261021, 1338000, 1348570, 1337990, 1343450, 3_636_644.4, 27_069)
    r = q1_unit_consistency("113066", AssetClass.CB, [bad])
    assert r.status is Status.FAIL


def test_q1_passes_on_hand_unit_rows():
    """F-001 回归：「手」单位行（m≈100）是合法的，不得判错。

    588000 20261008 真实行：raw_close=1537, amount=8,461,733,888, raw_vol=54,050,871
    ⇒ m=101.86。旧实现（固定 scale ×1 + 1% 容差）在此报 10073.68% 假偏差（F-008）。
    """
    rows = [R(20261008, 1537, 1537, 1537, 1537, 8_461_733_888.0, 54_050_871)]
    r = q1_unit_consistency("588000", AssetClass.ETF, rows)
    assert r.status is Status.PASS
    assert r.n_pass == 1


def test_q1_passes_on_normal_vwap_drift():
    """F-008 回归：amount/vol 是 VWAP 不是 close，正常日内漂移不得判错。

    600000 20260722 形态：close=9.01，VWAP=8.8925（漂移 1.30%）。
    旧实现 1% 容差在此报假 FAIL。
    """
    rows = [stock(20260722, 9.01, 9.10, 8.85, 9.01, 355_700_000.0, 40_000_000)]
    r = q1_unit_consistency("600000", AssetClass.STOCK, rows)
    assert r.status is Status.PASS


def test_q1_skips_zero_volume():
    """停牌零成交 ⇒ SKIP，不算 FAIL。"""
    r = q1_unit_consistency("600000", AssetClass.STOCK,
                            [stock(20261021, 9.66, 9.66, 9.66, 9.66, 0.0, 0)])
    assert r.n_skip == 1


def test_q1_fails_on_amount_zero_with_volume():
    """有量无额 ⇒ 字段损坏，必须 FAIL（不能被当作零成交跳过）。"""
    r = q1_unit_consistency("600000", AssetClass.STOCK,
                            [stock(20261021, 9.66, 9.66, 9.66, 9.66, 0.0, 1000)])
    assert r.n_fail >= 1


def test_q1_skip_ratio_guard():
    """全跳过必须被判 FAIL —— 防「全 SKIP 当通过」的假绿。"""
    rows = [stock(20261021, 9.66, 9.66, 9.66, 9.66, 0.0, 0) for _ in range(10)]
    r = q1_unit_consistency("600000", AssetClass.STOCK, rows)
    assert r.status is Status.FAIL
    assert "SKIP" in r.detail


# ── Q1b 隐含倍数合法性（类别无关物理层）─────────────────────────
def test_q1b_passes_all_real_unit_shapes():
    """三类真实形态全过：股票 m≈1（600000）/ ETF m≈100（588000 手单位行）/ 转债 m≈10（113066）。"""
    cases = [
        ("600000", AssetClass.STOCK,
         [stock(20261021, 9.72, 9.76, 9.61, 9.66, 447_085_824.0, 46_256_249)]),
        ("588000", AssetClass.ETF,
         [R(20261008, 1537, 1537, 1537, 1537, 8_461_733_888.0, 54_050_871)]),
        ("113066", AssetClass.CB,
         [R(20261021, 1338000, 1348570, 1337990, 1343450, 36_366_444.0, 27_069)]),
    ]
    for sym, ac, rows in cases:
        r = q1b_volume_multiplier(sym, ac, rows)
        assert r.status is Status.PASS, f"{sym} 应 PASS: {r.samples}"


def test_q1b_catches_multiplier_1000():
    """注入：倍数 1000（字段损坏/口径灾难）⇒ 必须 FAIL（Q1b 的验收反例）。"""
    bad = stock(20261021, 9.72, 9.76, 9.61, 9.66, 447_085_824.0 * 1000, 46_256_249)
    r = q1b_volume_multiplier("600000", AssetClass.STOCK, [bad])
    assert r.status is Status.FAIL


def test_q1b_catches_multiplier_0p1():
    """注入：倍数 0.1（B股 900938 实测异口径形态）⇒ 必须 FAIL。"""
    # 900938 20000105 真实形态：raw_close=152 → 1.52 元，m≈0.10
    bad = R(20000105, 152, 152, 152, 152, 12_259.0, 80_000)
    r = q1b_volume_multiplier("900938", AssetClass.STOCK, [bad])
    assert r.status is Status.FAIL


def test_q1b_anchor_tolerance_calibration():
    """容差 ±45% 的边界：锚内漂移 40% PASS（实测极值 39.55% 的余量）；50% FAIL。"""
    at_40 = stock(20261021, 9.72, 9.76, 9.61, 9.66, 447_085_824.0 * 1.4, 46_256_249)
    at_50 = stock(20261021, 9.72, 9.76, 9.61, 9.66, 447_085_824.0 * 1.5, 46_256_249)
    assert q1b_volume_multiplier("600000", AssetClass.STOCK, [at_40]).status is Status.PASS
    assert q1b_volume_multiplier("600000", AssetClass.STOCK, [at_50]).status is Status.FAIL


def test_q1b_stricter_q1_catches_what_q1b_cannot():
    """分层证明：股票 m=10 时 Q1（类别契约）FAIL 而 Q1b（物理层）PASS。"""
    bad = stock(20261021, 9.72, 9.76, 9.61, 9.66, 447_085_824.0 * 10, 46_256_249)
    assert q1_unit_consistency("600000", AssetClass.STOCK, [bad]).status is Status.FAIL
    assert q1b_volume_multiplier("600000", AssetClass.STOCK, [bad]).status is Status.PASS


def test_q1b_skips_index_and_zero_volume():
    """指数 amount 不可信（F-003）整类 SKIP；零成交行 SKIP。"""
    idx = R(20261021, 274684, 276681, 268271, 269471, 399_853_617_152.0, 154_598_959)
    r = q1b_volume_multiplier("399006", AssetClass.INDEX, [idx])
    assert r.n_skip == 1
    zero = stock(20261021, 9.66, 9.66, 9.66, 9.66, 0.0, 0)
    r2 = q1b_volume_multiplier("600000", AssetClass.STOCK, [zero])
    assert r2.n_skip == 1


def test_q1b_catches_amount_zero_with_volume():
    """有量无额 ⇒ 字段损坏，必须 FAIL（与 Q1 同规则）。"""
    bad = stock(20261021, 9.66, 9.66, 9.66, 9.66, 0.0, 1000)
    r = q1b_volume_multiplier("600000", AssetClass.STOCK, [bad])
    assert r.n_fail >= 1


# ── Q2 OHLC ──────────────────────────────────────────────────────
def test_q2_passes():
    r = q2_ohlc("600000", AssetClass.STOCK,
                [stock(20261021, 9.72, 9.76, 9.61, 9.66, 1e8, 1e6)])
    assert r.status is Status.PASS


def test_q2_catches_high_below_close():
    """注入：high < close ⇒ 必须 FAIL。"""
    bad = stock(20261021, 9.72, 9.50, 9.61, 9.66, 1e8, 1e6)   # high 9.50 < close 9.66
    r = q2_ohlc("600000", AssetClass.STOCK, [bad])
    assert r.status is Status.FAIL


def test_q2_catches_nonpositive_price():
    bad = R(20261021, 0, 0, 0, 0, 1e8, 1e6)
    r = q2_ohlc("600000", AssetClass.STOCK, [bad])
    assert r.status is Status.FAIL


# ── Q3 涨跌幅 ────────────────────────────────────────────────────
def _series(closes):
    out = []
    for i, c in enumerate(closes):
        d = 20261001 + i
        out.append(stock(d, c, c, c, c, 1e8, 1e6))
    return out


def test_q3_normal_passes():
    r = q3_price_jump("600000", AssetClass.STOCK, _series([10.0, 10.5, 10.2]))
    assert r.status is Status.PASS


def test_q3_catches_10x_jump():
    """注入：价格跳 10 倍（单位错）⇒ WARN。"""
    r = q3_price_jump("600000", AssetClass.STOCK, _series([10.0, 100.0]))
    assert r.status is Status.WARN
    assert r.n_fail >= 1


def test_q3_exempts_exdiv_date():
    """除权日必须豁免 —— 否则分红季全是假阳性。"""
    # 10 派 5 元 ⇒ 价格从 10 掉到 9.5，超 10%? 不超。构造更极端：10 → 5（送股）
    rows = _series([10.0, 5.0])
    exdiv = {20261002}
    r = q3_price_jump("600000", AssetClass.STOCK, rows, exdiv_dates=exdiv)
    assert r.status is Status.PASS, "除权日跳空不该被判越界"
    # 对照：不豁免时会被抓
    r2 = q3_price_jump("600000", AssetClass.STOCK, rows, exdiv_dates=set())
    assert r2.n_fail >= 1


def test_q3_star_market_wider_limit():
    """科创板 ±20% ⇒ 15% 波动不该报。"""
    r = q3_price_jump("688235", AssetClass.STOCK, _series([10.0, 11.5]))
    assert r.status is Status.PASS


# ── Q4 缺失 ──────────────────────────────────────────────────────
def test_q4_no_missing():
    cal = {20261001, 20261002, 20261003}
    r = q4_missing("600000", [20261001, 20261002, 20261003], cal,
                   as_of=20261003, active_threshold_days=30)
    assert r.status is Status.PASS


def test_q4_catches_missing_middle_day():
    cal = {20261001, 20261002, 20261003}
    r = q4_missing("600000", [20261001, 20261003], cal,
                   as_of=20261003, active_threshold_days=30)
    assert r.status is Status.FAIL
    assert "缺 1 日" in r.samples[0]


def test_q4_inactive_symbol_is_skipped_not_failed():
    """退市/长停标的末日停在过去是**正常**的，不得判缺失。"""
    cal = {20261001, 20261002, 20261003, 20261201}
    r = q4_missing("110001", [20261001, 20261002, 20261003], cal,
                   as_of=20261201, active_threshold_days=30)
    assert r.n_skip == 1
    assert "非活跃" in r.detail


def test_q4_all_skip_is_not_pass():
    """若所有标的都判非活跃 ⇒ 每条都是 SKIP，不得伪装成 PASS（假绿防护）。"""
    cal = {20261001, 20261201}
    results = [
        q4_missing(f"11000{i}", [20261001], cal,
                   as_of=20261201, active_threshold_days=30)
        for i in range(10)
    ]
    assert all(x.n_skip == 1 for x in results)
    assert all(x.status is Status.SKIP for x in results)
    # 报告层据此判定：SKIP 率 100% > 阈值 ⇒ 整批 FAIL
    total, skipped = len(results), sum(1 for x in results if x.status is Status.SKIP)
    assert skipped / total > 0.05


# ── Q5 复权恒等式 ────────────────────────────────────────────────
def test_q5_passes_when_adj_only_smooths():
    """复权只抹平跳空，涨跌幅只会变小。"""
    raw = [10.0, 9.0, 9.2]        # 原始有跳空
    adj = [9.5, 9.0, 9.2]         # 复权后连续
    r = q5_adjust_identity("600000", raw, adj)
    assert r.status is Status.PASS


def test_q5_catches_adj_creating_volatility():
    """注入：复权后涨跌幅比原始更大 ⇒ 必须 FAIL（因子算错）。"""
    raw = [10.0, 10.0, 10.0]
    adj = [10.0, 15.0, 10.0]      # 凭空造出 50% 波动
    r = q5_adjust_identity("600000", raw, adj)
    assert r.status is Status.FAIL


# ── 交易日历 ─────────────────────────────────────────────────────
def test_build_trading_calendar_filters_sparse_dates():
    """稀疏日期（周末/假日）不应进日历。"""
    last_dates = [20261001] * 100 + [20261002] * 100 + [20261003] * 10
    cal = build_trading_calendar(last_dates)
    assert 20261001 in cal
    assert 20261002 in cal
    assert 20261003 not in cal, "只有 10% 标的的日期应被过滤"
