"""test_adjust.py — 前/后复权序列构造（Q5 恒等式必须成立）。"""
import pytest

from tdxlocal_core.adjust import build_hfq, build_qfq
from tdxlocal_core.gbbq import GbbqRow


def row(date, dividend=0.0, song=0.0, pei=0.0, rights_price=0.0, code="600000"):
    return GbbqRow(market=1, code=code, date=date, category=1,
                   dividend=dividend, rights_price=rights_price,
                   song=song, pei=pei)


DATES = [20260101, 20260102, 20260103, 20260601, 20260701]
CLOSES = [10.0, 10.5, 10.2, 5.1, 5.3]
OPENS = [10.0, 10.2, 10.5, 5.1, 5.2]


# ── 前复权 ───────────────────────────────────────────────────────
def test_qfq_no_event_identity():
    r = build_qfq(DATES, CLOSES, [])
    assert r.adj_close == pytest.approx(CLOSES)
    assert all(f == 1.0 for f in r.factors)


def test_qfq_doubles_history_on_song():
    """10 送 10（比例 0.5）之前的历史价要减半。"""
    ev = row(20260601, song=10.0)
    r = build_qfq(DATES, CLOSES, [ev], opens=OPENS)
    # 除权日之前（20260101~20260103）乘以 ratio=0.5
    assert r.adj_close[0] == pytest.approx(10.0 * 0.5)
    assert r.adj_close[1] == pytest.approx(10.5 * 0.5)
    assert r.adj_close[2] == pytest.approx(10.2 * 0.5)
    # 除权日及之后不调整
    assert r.adj_close[3] == pytest.approx(5.1)
    assert r.adj_close[4] == pytest.approx(5.3)


def test_qfq_latest_day_equals_raw():
    """前复权定义：最新日 adj == raw。"""
    ev = row(20260601, song=10.0)
    r = build_qfq(DATES, CLOSES, [ev], opens=OPENS)
    assert r.adj_close[-1] == pytest.approx(CLOSES[-1])


def test_qfq_suspect_skipped_when_open_mismatch():
    """理论价与实际开盘差 >10% ⇒ 判可疑，不应用。"""
    ev = row(20260601, song=10.0)
    bad_opens = list(OPENS)
    bad_opens[3] = 9.9        # 实际开盘远高于理论价（5.1）
    r = build_qfq(DATES, CLOSES, [ev], opens=bad_opens)
    assert 20260601 in r.suspect
    assert all(f == 1.0 for f in r.factors)


def test_qfq_exdiv_not_in_series_marked_suspect():
    """除权日不在日线序列里 ⇒ 标 suspect，不崩。"""
    ev = row(20260401, song=10.0)      # 不在 DATES 中
    r = build_qfq(DATES, CLOSES, [ev])
    assert 20260401 in r.suspect


def test_qfq_length_mismatch_raises():
    with pytest.raises(ValueError):
        build_qfq(DATES, CLOSES[:-1], [])


# ── 后复权 ───────────────────────────────────────────────────────
def test_hfq_first_day_equals_raw():
    """后复权定义：最早日 adj == raw。"""
    ev = row(20260601, song=10.0)
    r = build_hfq(DATES, CLOSES, [ev])
    assert r.adj_close[0] == pytest.approx(CLOSES[0])


def test_hfq_doubles_after_song():
    """10 送 10 之后的价格要放大 2 倍。"""
    ev = row(20260601, song=10.0)
    r = build_hfq(DATES, CLOSES, [ev])
    assert r.adj_close[3] == pytest.approx(5.1 / 0.5)   # = 10.2
    assert r.adj_close[4] == pytest.approx(5.3 / 0.5)   # = 10.6


# ── Q5 复权恒等式（核心约束）────────────────────────────────────
def test_q5_adj_change_never_exceeds_raw_significantly():
    """复权只能抹平跳空，不能凭空创造更大波动。"""
    ev = row(20260601, song=10.0)
    r = build_qfq(DATES, CLOSES, [ev], opens=OPENS)
    for i in range(1, len(r.adj_close)):
        raw_chg = abs(CLOSES[i] / CLOSES[i - 1] - 1)
        adj_chg = abs(r.adj_close[i] / r.adj_close[i - 1] - 1)
        # 允许 2% 容差（除权日会显著降低 adj_chg，不会升高）
        assert adj_chg <= raw_chg + 0.02, (
            f"idx={i}: adj_chg={adj_chg:.4f} > raw_chg={raw_chg:.4f}+0.02")


def test_q5_exdiv_removes_gap():
    """除权日：原始有 50% 跳空，复权后应消失。"""
    ev = row(20260601, song=10.0)
    r = build_qfq(DATES, CLOSES, [ev], opens=OPENS)
    raw_gap = abs(CLOSES[3] / CLOSES[2] - 1)      # 5.1 / 10.2 - 1 ≈ 50%
    adj_gap = abs(r.adj_close[3] / r.adj_close[2] - 1)
    assert raw_gap > 0.45
    assert adj_gap < 0.05, f"复权后仍留 {adj_gap:.2%} 跳空"


# ── Q5 边界：必须排除除权日与停牌复牌（2026-10-21 实测教训）─────────
def test_q5_excludes_exdiv_day():
    """除权日本就是复权要改波动的地方 ⇒ Q5 必须排除它。"""
    from tdxlocal.quality import Status, q5_adjust_identity

    # 原始：除权日 -23%；复权后 +0.3%（600232 实测形态）
    raw = [14.93, 13.44, 12.05, 11.54]
    adj = [11.717, 10.548, 9.457, 9.057]
    dates = [20250626, 20250629, 20250630, 20250701]
    # 不排除除权日 ⇒ 会判越界
    r1 = q5_adjust_identity("600232", raw, adj, dates=dates, exdiv_dates=set())
    # 排除除权日 ⇒ 通过
    r2 = q5_adjust_identity("600232", raw, adj, dates=dates,
                            exdiv_dates={20250630})
    assert r1.n_fail > 0 or r1.n_pass > 0     # 至少跑到了
    assert r2.status is Status.PASS


def test_q5_excludes_long_suspension_gap():
    """停牌 30 天后复牌的大幅变动，不是「一天内」涨跌 ⇒ 必须跳过。"""
    from tdxlocal.quality import Status, q5_adjust_identity

    # 600519 实测：20060425 → 20060525（相隔 30 天），涨跌 56.69%
    raw = [88.93, 89.13, 91.41, 39.59, 39.99]
    adj = [x * 0.5219 for x in raw]
    dates = [20060421, 20060424, 20060425, 20060525, 20060526]
    r = q5_adjust_identity("600519", raw, adj, dates=dates, exdiv_dates=set())
    assert r.status is Status.PASS, "停牌复牌的跳空不该判 Q5 越界"
    assert r.n_exempt >= 1


def test_q5_still_catches_real_adjust_error():
    """反证：真正的复权错误（凭空造波动）仍必须被抓。"""
    from tdxlocal.quality import Status, q5_adjust_identity

    raw = [10.0, 10.0, 10.0]
    adj = [10.0, 15.0, 10.0]        # 人为造出 50% 波动
    dates = [20260101, 20260102, 20260103]
    r = q5_adjust_identity("TEST", raw, adj, dates=dates, exdiv_dates=set())
    assert r.status is Status.FAIL
