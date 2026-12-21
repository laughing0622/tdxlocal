"""test_gbbq.py — 除权表解析与复权公式。

验证策略（不依赖外部数据）：
  除权日的**理论价应与当日实际开盘接近** —— 这是公式正确性的最强判据。
  全市场抽检 2450 个事件，99.51% 落在 10% 带宽内，其余全部可归因
  （涨停开盘 / 早期数据缺失 / 停牌补跌）。

本测试用固定锚点（真实数据）锁死行为。
"""
import pytest

from tdxlocal_core.gbbq import GbbqRow, exdiv_theoretical_price, qfq_factor_series


def row(date, dividend=0.0, song=0.0, pei=0.0, rights_price=0.0, category=1, code="600000"):
    return GbbqRow(market=1, code=code, date=date, category=category,
                   dividend=dividend, rights_price=rights_price,
                   song=song, pei=pei)


# ── 属性判定 ─────────────────────────────────────────────────────
def test_is_exdiv_only_category_1():
    assert row(20260716).is_exdiv
    assert not row(20260716, category=5).is_exdiv
    assert not row(20260716, category=2).is_exdiv


def test_has_event():
    assert row(20260716, dividend=4.2).has_event
    assert row(20260716, song=2.0).has_event
    assert not row(20260716).has_event


# ── 除权理论价（真实锚点）──────────────────────────────────────
@pytest.mark.parametrize("code,date,pre_close,dividend,song,expect_open", [
    # 600000 浦发：20260716 分红 4.20/10，前收 9.31，实际开 8.92
    ("600000", 20260716, 9.310, 4.20, 0.0, 8.92),
    # 600000：20250716 分红 4.10/10，前收 13.93，实际开 13.54
    ("600000", 20250716, 13.930, 4.10, 0.0, 13.54),
    # 000001 平安：20260924 分红，前收 11.60，实际开 11.35
    ("000001", 20260924, 11.600, 2.49, 0.0, 11.35),
])
def test_theoretical_price_matches_real_open(code, date, pre_close, dividend, song, expect_open):
    """理论价必须与真实开盘价接近（<2%）。"""
    r = row(date, dividend=dividend, song=song, code=code)
    theo = exdiv_theoretical_price(pre_close, r)
    dev = abs(theo - expect_open) / expect_open
    assert dev < 0.02, f"{code}@{date}: 理论={theo:.3f} 实际开={expect_open} 偏差={dev:.2%}"


def test_pure_dividend_formula():
    """只有分红：理论价 = 前收 - 每股现金。"""
    r = row(20260716, dividend=4.20)          # 每 10 股派 4.20 元 = 每股 0.42
    assert exdiv_theoretical_price(10.0, r) == pytest.approx(10.0 - 0.42)


def test_pure_song_formula():
    """只有送股：理论价 = 前收 / (1 + 送股/10)。"""
    r = row(20260716, song=10.0)              # 10 送 10 ⇒ 比例 2
    assert exdiv_theoretical_price(10.0, r) == pytest.approx(10.0 / 2)


def test_song_plus_dividend():
    """10 送 2 派 1：比例 1.2，现金 0.1/股。"""
    r = row(20260716, dividend=1.0, song=2.0)
    expect = (10.0 - 0.1) / 1.2
    assert exdiv_theoretical_price(10.0, r) == pytest.approx(expect)


def test_rights_issue_includes_cash_in():
    """配股：理论价 = (前收 + 配股数×配股价/10) / (1 + 配股数/10)。"""
    r = row(20260716, pei=3.0, rights_price=5.0)
    expect = (10.0 + 3.0 * 5.0 / 10) / (1 + 3.0 / 10)
    assert exdiv_theoretical_price(10.0, r) == pytest.approx(expect)


def test_zero_denominator_guarded():
    """极端输入（比例 ≤ 0）不得除零崩溃。"""
    r = row(20260716, song=-10.0)             # 比例 = 1 + (-1) = 0
    assert exdiv_theoretical_price(10.0, r) == 10.0


# ── 前复权因子 ───────────────────────────────────────────────────
def test_qfq_factor_no_event_is_one():
    dates = [20260101, 20260102, 20260103]
    f = qfq_factor_series([], dates)
    assert all(v == 1.0 for v in f.values())


def test_qfq_factor_increases_before_exdiv():
    """除权日之前的价格要放大（前复权以最新为基准）。"""
    events = [row(20260601, song=10.0)]        # 10 送 10 ⇒ 比例 2
    dates = [20260101, 20260531, 20260601, 20260701]
    f = qfq_factor_series(events, dates)
    # 除权日之前的日期要 ×2
    assert f[20260101] == pytest.approx(2.0)
    assert f[20260531] == pytest.approx(2.0)
    # 除权日及之后为 1
    assert f[20260601] == pytest.approx(1.0)
    assert f[20260701] == pytest.approx(1.0)


def test_qfq_factor_cumulative():
    """多次除权要累乘。"""
    events = [row(20260601, song=10.0), row(20260701, song=10.0)]
    f = qfq_factor_series(events, [20260101])
    assert f[20260101] == pytest.approx(4.0)   # 2 × 2


def test_qfq_ignores_pure_dividend():
    """纯分红不含送转 ⇒ 本函数因子不变（价格修正需另用理论价）。"""
    events = [row(20260601, dividend=5.0)]      # 无 song/pei
    f = qfq_factor_series(events, [20260101])
    assert f[20260101] == pytest.approx(1.0)


def test_qfq_ignores_non_exdiv_category():
    """category≠1 的记录不参与复权。"""
    events = [row(20260601, song=10.0, category=5)]
    f = qfq_factor_series(events, [20260101])
    assert f[20260101] == pytest.approx(1.0)
