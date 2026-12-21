"""test_api.py — 统一数据接口层（三层：行情 / 元数据 / 财务）。"""
from pathlib import Path

import pytest

from tdxlocal.api import TdxBarsSource, _find_root, infer_market, open_tdx

VIP = Path(r"D:\ProgramFiles\tdx\vipdoc")
HAS_REAL = VIP.is_dir()


# ── 市场推断（对照实测权威输出）──────────────────
# 200011 是深 B：实测 200011→.SZ（回归锚点）
@pytest.mark.parametrize("code,want", [
    ("600000", "sh"), ("688235", "sh"), ("510300", "sh"), ("588000", "sh"),
    ("500001", "sh"), ("110059", "sh"), ("113066", "sh"), ("900901", "sh"),
    ("000001", "sz"), ("300750", "sz"), ("159562", "sz"), ("200011", "sz"),
    ("920002", "bj"), ("880001", "bj"), ("430047", "bj"),
])
def test_infer_market(code, want):
    assert infer_market(code) == want


def test_infer_market_accepts_suffix():
    """带后缀也能处理（取前 6 位）。"""
    assert infer_market("600000.SH") == "sh"


# ── 找安装目录 ──────────────────────────────────────────────────
def test_open_tdx_finds_root():
    if not HAS_REAL:
        pytest.skip("本机无 vipdoc")
    t = open_tdx()
    assert t.roots.vipdoc.is_dir()
    assert t.roots.hq_cache.is_dir()


def test_open_tdx_bad_path(tmp_path):
    with pytest.raises(FileNotFoundError):
        _find_root(tmp_path)


# ── ① 行情 ──────────────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_bars_daily_shape():
    t = open_tdx()
    rows = t.bars("600000", count=5)
    assert len(rows) == 5
    keys = set(rows[0])
    assert {"date", "open", "high", "low", "close",
            "volume", "amount"} <= keys
    # 下游契约只要求这四个
    assert {"date", "high", "low", "close"} <= keys


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_bars_daily_sorted_ascending():
    t = open_tdx()
    rows = t.bars("600000", count=30)
    dates = [r["date"] for r in rows]
    assert dates == sorted(dates), "必须升序"
    assert all(len(d) == 8 and d.isdigit() for d in dates), "date 须 YYYYMMDD"


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_bars_unit_normalized():
    """单位归一：额/(量×价) 应≈1（价元/量股/额元）。"""
    t = open_tdx()
    for r in t.bars("600000", count=5):
        if r["volume"] and r["close"]:
            ratio = r["amount"] / (r["volume"] * r["close"])
            assert 0.9 < ratio < 1.1, f"单位未归一: ratio={ratio}"


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_bars_price_plausible():
    """价格必须在合理量级，防除错倍率。"""
    t = open_tdx()
    for code in ("600000", "000001", "300750"):
        rows = t.bars(code, count=3)
        assert rows, f"{code} 无数据"
        for r in rows:
            assert 0.01 < r["close"] < 100000, f"{code} 价格异常: {r['close']}"


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_bars_minute_price_is_yuan():
    """分钟线价格已是元，不能再除日线倍率（实测 510300 raw=4.685）。"""
    t = open_tdx()
    rows = t.bars("510300", period="5m", count=3)
    if not rows:
        pytest.skip("无 5 分钟数据")
    for r in rows:
        assert 0.1 < r["close"] < 10000, f"分钟线价格异常: {r['close']}"


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_bars_missing_symbol_returns_empty():
    t = open_tdx()
    assert t.bars("999999") == []


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_bars_unknown_period():
    t = open_tdx()
    assert t.bars("600000", period="1h") == []


# ── ② 元数据 ────────────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_names():
    t = open_tdx()
    assert t.name_of("600000") == "浦发银行"
    assert t.name_of("300750") == "宁德时代"
    # 999999 是上证指数（有名称，非空）
    assert t.name_of("999999") == "上证指数"
    # 用一个真正不存在的代码
    assert t.name_of("777777") == ""


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_pinyin():
    t = open_tdx()
    assert t.pinyin_of("600000")


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_industries():
    t = open_tdx()
    v = t.industries("600000")
    assert v["tdx"].startswith("T")
    assert v["sw"].startswith("X")


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_industries_missing():
    t = open_tdx()
    assert t.industries("999999") == {}


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_blocks_of_reverse_lookup():
    """反查：600000 必在「沪深300」里。"""
    t = open_tdx()
    names = t.blocks_of("600000", kind="all")
    assert "沪深300" in names
    assert len(names) > 5


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_blocks_of_unknown_code():
    t = open_tdx()
    # 999999 是上证指数，在「精选指数」里（不是空）
    assert "精选指数" in t.blocks_of("999999", kind="all")
    # 真正不存在的代码
    assert t.blocks_of("777777", kind="all") == []


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_blocks_sizes():
    t = open_tdx()
    assert len(t.blocks("gn")) > 250
    assert len(t.blocks("fg")) > 140
    assert len(t.blocks("zs")) > 100


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_fund_blocks():
    t = open_tdx()
    assert len(t.fund_blocks()) >= 30


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_symbols():
    t = open_tdx()
    sh = t.symbols("sh")
    assert len(sh) > 5000
    assert all(len(c) == 6 and c.isdigit() for c in sh[:100])


# ── ③ 财务 ──────────────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_periods_are_strings_sorted():
    t = open_tdx()
    ps = t.periods()
    assert len(ps) > 100
    assert all(isinstance(p, str) and len(p) == 8 for p in ps)
    assert ps == sorted(ps)


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_base_row_units_are_yuan():
    """base.dbf 金额必须已从千元换算成元。"""
    t = open_tdx()
    r = t.base_row("600000")
    assert r is not None
    assert 5e12 < r["total_assets"] < 2e13, r["total_assets"]
    assert 1 < r["bps"] < 1000


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_base_row_missing():
    t = open_tdx()
    assert t.base_row("999999") is None


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_financials_returns_all_named_fields():
    t = open_tdx()
    fin = t.financials("600000", periods=["20260630"])
    assert "20260630" in fin
    row = fin["20260630"]
    assert len(row) == 148, f"字段数 {len(row)}"
    assert row["income.revenue"] > 0
    assert row["balancesheet.total_assets"] > 0


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_financials_unknown_code():
    t = open_tdx()
    assert t.financials("999999", periods=["20260630"]) == {}


# ── 通用行情源适配器 ────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_bars_source_duck_type():
    """get_bars/get_ticks/get_price_bounds 鸭子类型契约。"""
    src = TdxBarsSource(open_tdx())
    rows = src.get_bars("600000", period="1d", count=5)
    assert len(rows) == 5
    assert {"date", "high", "low", "close"} <= set(rows[0])
    assert src.get_ticks(["600000"]) == {}
    assert src.get_price_bounds(["600000"]) == {}


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_bars_source_rejects_non_daily():
    """非 1d 交给链上后继源（返回空，不抛错）。"""
    src = TdxBarsSource(open_tdx())
    assert src.get_bars("600000", period="tick", count=5) == []
