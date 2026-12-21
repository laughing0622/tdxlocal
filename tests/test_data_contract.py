# -*- coding: utf-8 -*-
"""test_data_contract.py — 数据契约：接口"能算 / 不能算"必须由断言钉住。

对应 `docs/ISSUES.md` 的 P0/P1 五条（I-01…I-06）。每条修复都带一个
会失败的断言场景——否则"修好了"只是说法，不是事实。
"""
from __future__ import annotations

import json
import struct
import time
from pathlib import Path

import pytest

from tdxlocal_core import binary, financial, net
from tdxlocal import volume
from tdxlocal.api import TDXClient
from tdxlocal_core.ts import TSReader

FIX = Path(__file__).resolve().parent / "fixtures"
MINI = FIX / "mini_vipdoc"
EXP = json.loads((FIX / "expectations.json").read_text(encoding="utf-8"))
REAL_GBBQ = Path(r"D:\ProgramFiles\tdx\T0002\hq_cache\gbbq")


# ── I-05 深市指数量额不可信 ⇒ None（价格照给）────────────────────
def test_sz_index_volume_and_amount_are_none():
    c = TDXClient(install=MINI)
    bars = c.bars("399001.SZ", count=10)
    assert bars, "fixture 应含深成指一根"
    assert bars[-1]["close"] == pytest.approx(11100.0)
    assert bars[-1]["volume"] is None
    assert bars[-1]["amount"] is None


def test_sh_index_volume_and_amount_are_kept():
    c = TDXClient(install=MINI)
    bars = c.bars("000001.SH", count=10)
    assert len(bars) == 3
    assert bars[-1]["close"] == pytest.approx(3670.0)
    assert bars[-1]["volume"] is not None
    assert bars[-1]["amount"] is not None


# ── I-03 交易日历必须给 pretrade_date ────────────────────────────
def test_trade_cal_has_pretrade_date():
    r = TSReader(MINI)
    cal = r.trade_cal()
    assert [x["cal_date"] for x in cal] == ["20260107", "20260106", "20260105"]
    m = {x["cal_date"]: x["pretrade_date"] for x in cal}
    assert m["20260107"] == "20260106"
    assert m["20260106"] == "20260105"
    assert m["20260105"] is None            # 序列首日客观无前值


def test_trade_cal_pretrade_survives_start_filter():
    """按 start_date 截取后，区间首日仍要带出区间外的前一交易日。"""
    r = TSReader(MINI)
    cal = r.trade_cal(start_date="20260106")
    m = {x["cal_date"]: x["pretrade_date"] for x in cal}
    assert m["20260106"] == "20260105"


# ── I-02 报告期只列有数据的（空壳期不进列表）─────────────────────
def test_list_periods_skips_empty_shell(tmp_path):
    for name, size in [("gpcw20260630.dat", 2048), ("gpcw20260930.dat", 2048),
                       ("gpcw20261231.dat", 20)]:
        (tmp_path / name).write_bytes(b"\x00" * size)
    assert financial.list_periods(tmp_path) == [20260630, 20260930]
    assert financial.list_periods(tmp_path, include_empty=True) == [
        20260630, 20260930, 20261231]


# ── I-01 股本变迁类的解码垃圾必须变 None ─────────────────────────
def _xdxr_body(rows) -> bytes:
    """手工拼一个 0x000F 响应体；row = (category, four_floats)。"""
    parts = [b"\x00" * 9, struct.pack("<H", len(rows))]
    for category, floats in rows:
        parts += [
            struct.pack("<B6s", 1, b"600000"),
            b"\x00",
            struct.pack("<I", 20030103),
            struct.pack("<B", category),
            struct.pack("<ffff", *floats),
        ]
    return b"".join(parts)


def test_xdxr_rejects_garbage_share_counts():
    """位模式=1 时 decode_volume 会还原出 5.877e-39；必须变成 None。"""
    tiny = struct.unpack("<f", struct.pack("<I", 1))[0]
    rows = net._parse_xdxr_body(_xdxr_body([(6, (tiny, tiny, tiny, tiny))]))
    assert len(rows) == 1
    r = rows[0]
    assert r["category"] == 6
    assert r["category_mapped"] is False
    for key in ("panqianliutong", "qianzongguben", "panhouliutong", "houzongguben"):
        assert r[key] is None, f"{key} 应为 None，实际 {r[key]!r}"


def test_xdxr_category_1_is_dividend_and_mapped():
    rows = net._parse_xdxr_body(_xdxr_body([(1, (4.2, 0.0, 0.0, 0.0))]))
    assert rows[0]["fenhong"] == pytest.approx(4.2)
    assert rows[0]["category_mapped"] is True


def test_xdxr_does_not_return_nan_or_absurd_shares():
    """全类别扫描：任何股本字段要么合理，要么 None；不许 NaN / 1e-39 量级。"""
    tiny = struct.unpack("<f", struct.pack("<I", 1))[0]
    cats = [1, 2, 3, 5, 6, 8, 9, 11, 12, 13, 14]
    rows = net._parse_xdxr_body(_xdxr_body([(c, (tiny, 0.0, tiny, 0.0)) for c in cats]))
    assert len(rows) == len(cats)
    for r in rows:
        for key in ("panqianliutong", "qianzongguben", "panhouliutong", "houzongguben"):
            v = r.get(key)
            if v is None:
                continue
            assert v == v, f"NaN 泄漏: {key}"                       # noqa: PLR0124
            assert 1e3 <= v <= 1e13, f"越界值泄漏: {key}={v!r}"


# ── I-04 industry 不许拿行业代码冒充行业名 ───────────────────────
def test_stock_basic_industry_is_not_a_code():
    try:
        r = TSReader()
        rows = r.stock_basic(ts_code="600000.SH")
    except FileNotFoundError:
        pytest.skip("本机无 vipdoc")
    if not rows:
        pytest.skip("本机无该标的名表")
    row = rows[0]
    assert row["industry"] == "", "tushare 的 industry 是中文名；本地无映射须留空"
    assert row["industry_name"] == ""
    code = row["industry_code"]
    assert code == "" or code[0].isalpha(), f"行业代码形状异常: {code!r}"


# ── I-14 成交量 ×100 溢出必须还原 ───────────────────────────────
def test_volume_overflow_is_restored():
    """reserved 高 24 位 = 0xC36400 时 real = volRaw×100 + (rsv & 0xFF)。

    真实案例 sh510050 20150629 若按 raw 读会低估 100 倍（实测 amount/price
    与 volRaw 差 100.8×）。
    """
    case = EXP["expectations"]["sh510050_overflow"]
    raws = binary.read_day_file(MINI / "vipdoc/sh/lday/sh510050.day")
    assert raws[0].rsv & 0xFFFFFF00 == binary.VOLUME_OVERFLOW_MARK
    assert raws[0].volume == case["restored_volume"]
    assert raws[0].volume == case["raw_volume"] * 100 + case["reserved_low_byte"]

    iv = volume.implied_volume(raws[0].close, raws[0].amount, raws[0].volume, 1000)
    assert 0.95 <= iv.unit_factor <= 1.05, f"还原后隐含倍数应≈1，实际 {iv.unit_factor}"


def test_index_reserved_is_not_treated_as_overflow():
    """指数/板块的 reserved 是涨跌家数，绝不能触发成交量还原。"""
    for name, mk in (("sh000001", "sh"), ("sz399001", "sz")):
        raws = binary.read_day_file(MINI / f"vipdoc/{mk}/lday/{name}.day")
        assert raws
        for r in raws:
            assert r.rsv & 0xFFFFFF00 != binary.VOLUME_OVERFLOW_MARK
            assert r.volume < 10**9, f"{name} 的量被误判为溢出: {r.volume}"


# ── I-15 指数涨跌家数（市场宽度）────────────────────────────────
def test_index_breadth_extracted():
    """指数的 reserved = 涨跌家数（低16涨 / 高16跌），个股不输出。"""
    c = TDXClient(install=MINI)
    bars = c.bars("000001.SH", count=10)
    assert (bars[-1]["up_count"], bars[-1]["down_count"]) == (291, 2037)
    assert (bars[0]["up_count"], bars[0]["down_count"]) == (1070, 1228)
    assert (bars[1]["up_count"], bars[1]["down_count"]) == (1853, 437)

    stock = c.bars("600000.SH", count=1)
    assert stock[-1]["up_count"] is None and stock[-1]["down_count"] is None


# ── I-16 官方休市表（可判未来）──────────────────────────────────
def test_official_calendar_covers_future():
    from tdxlocal.holidays import load_holidays, pretrade_date, trade_days

    path = Path(__file__).resolve().parents[1] / "data" / "zhb" / "needini.dat"
    if not path.is_file():
        pytest.skip("本机无 needini.dat")
    table = load_holidays(path)
    assert 2026 in table.by_year and 2027 in table.by_year   # 含未来年份

    days = trade_days(table, "20261001", "20261012")
    assert days == ["20261008", "20261009", "20261012"]       # 国庆连休
    assert pretrade_date(table, "20261008") == "20260930"     # 跨长假


def test_ts_trade_cal_official_matches_expected():
    r = TSReader(MINI)
    try:
        cal = r.trade_cal(source="official", start_date="20261001", end_date="20261012")
    except FileNotFoundError:
        pytest.skip("本机无 needini.dat")
    got = {x["cal_date"]: x["pretrade_date"] for x in cal}
    assert got["20261008"] == "20260930"
    assert "20261001" not in got                                # 国庆当天休市


# ── I-19 ETF 份额折算（category=11）────────────────────────────
def test_etf_share_convert_changes_factor():
    """159806 在 20220114 折算（song=3.0 ⇒ 份额×3、价格÷3），因子应跳 3 倍。"""
    try:
        r = TSReader()
        if not (r._c.roots.hq_cache / "gbbq").is_file():      # noqa: SLF001
            pytest.skip("本机无 gbbq")
    except FileNotFoundError:
        pytest.skip("本机无 vipdoc")
    rows = r.adj_factor(ts_code="159806.SZ",
                        start_date="20220110", end_date="20220120")
    if not rows:
        pytest.skip("本机无该 ETF 日线")
    f = {x["trade_date"]: x["adj_factor"] for x in rows}
    before = f["20220113"]
    after = f["20220114"]
    assert after / before == pytest.approx(3.0, rel=0.001), f"折算因子未生效: {f}"


# ── I-06 除权索引缓存：第二次必须毫秒级 ─────────────────────────
def test_gbbq_index_cache_hits_on_second_call():
    if not REAL_GBBQ.is_file():
        pytest.skip("本机无 gbbq")
    from tdxlocal_core.gbbq import read_gbbq_index

    t0 = time.time()
    first = read_gbbq_index(REAL_GBBQ)
    cold = time.time() - t0
    t1 = time.time()
    second = read_gbbq_index(REAL_GBBQ)
    warm = time.time() - t1

    assert first.keys() == second.keys()
    assert warm < 2.0, f"缓存未命中：第二次耗时 {warm:.1f}s（冷启动 {cold:.1f}s）"


def test_adj_factor_uses_cache_not_full_parse():
    """复权因子不应再触发全表解密（第二次调用应远快于首次）。"""
    try:
        r = TSReader()
        if not (r._c.roots.hq_cache / "gbbq").is_file():   # noqa: SLF001
            pytest.skip("本机无 gbbq")
    except FileNotFoundError:
        pytest.skip("本机无 vipdoc")
    t0 = time.time()
    a = r.adj_factor(ts_code="600000.SH", start_date="20261020")
    first = time.time() - t0
    t1 = time.time()
    b = r.adj_factor(ts_code="600000.SH", start_date="20261020")
    second = time.time() - t1
    assert a == b
    assert second < 2.0, f"第二次仍慢: {second:.1f}s（首次 {first:.1f}s）"

# ── I-17 板块结构化通道（绕开本地 400 成员上限）────────────────
def test_block_protocol_helpers():
    """交易所板块号映射（离线可测；来自 tdx2db `exchangeBlockCode`）。"""
    from tdxlocal_core.net import _exchange_block_code as ex

    assert ex("880594") == 20000 + 594          # 沪深板块指数
    assert ex("sh880594") == 20000 + 594
    assert ex("000300") == 31000 + 300          # 指数
    assert ex("399001") == 30000 + 1            # 深证成指
    assert ex("899050") == 32000 + 50           # 北证50
    assert ex("HKHSI") == 20000                 # 港股指数（无数字时取 0）


def test_block_protocol_bypasses_400_cap():
    """一带一路本地被截断在 400，协议通道应显著更大。"""
    from tdxlocal_core.net import HqClient

    hq = HqClient()
    try:
        hq.connect()
    except Exception as exc:                      # noqa: BLE001
        pytest.skip(f"无行情服务器连接: {type(exc).__name__}")
    try:
        lst = hq.get_block_list(3, count=400)
        if not lst:
            pytest.skip("板块列表为空（服务器未返回）")
        byname = {x["name"]: x["code"] for x in lst}
        code = byname.get("一带一路")
        if not code:
            pytest.skip("本次列表中无「一带一路」")
        members = hq.get_block_members(code, count=1500)
        assert len(members) > 400, f"协议通道未突破 400 上限: {len(members)}"
        assert all(m["code"].isdigit() for m in members[:20])
    finally:
        hq.close()


# ── I-24 除权日交叉验证（价格跳空 vs gbbq 事件）──────────────────
def test_q7_xdxr_crosscheck_flags_both_sides():
    from tdxlocal.quality import q7_xdxr_crosscheck
    from types import SimpleNamespace as NS

    rows = [
        {"date": 20260105, "close": 10.0},
        {"date": 20260106, "close": 10.1},      # 正常
        {"date": 20260107, "close": 6.7},       # 跳空 -34%：疑似除权但无事件
        {"date": 20260108, "close": 6.8},       # 有事件但无跳空
    ]
    events = [NS(date=20260108)]
    rep = q7_xdxr_crosscheck(rows, events)
    assert [x["date"] for x in rep["suspected_but_no_event"]] == [20260107]
    assert [x["date"] for x in rep["event_but_no_jump"]] == [20260108]
    assert rep["checked_days"] == 4


def test_q7_xdxr_crosscheck_clean_series():
    from tdxlocal.quality import q7_xdxr_crosscheck

    rows = [{"date": 20260105 + i, "close": 10.0 + i * 0.05} for i in range(10)]
    rep = q7_xdxr_crosscheck(rows, [])
    assert rep["suspected_but_no_event"] == []
    assert rep["event_but_no_jump"] == []
