"""test_public.py — 开源接口（mootdx 兼容 + 增量增强）。"""
from pathlib import Path

import pytest

import tdxlocal
from tdxlocal import NotSupported, StdReader, get_stock_market, reader, to_data

VIP = Path(r"D:\ProgramFiles\tdx\vipdoc")
HAS_REAL = VIP.is_dir()


# ── 顶层导出 ──────────────────────────────────────────────
def test_top_level_exports():
    assert hasattr(tdxlocal, "reader")
    assert hasattr(tdxlocal, "StdReader")
    assert hasattr(tdxlocal, "NotSupported")
    assert hasattr(tdxlocal, "to_data")
    assert tdxlocal.__version__


def test_get_stock_market():
    assert get_stock_market("600000") == "sh"
    assert get_stock_market("000001") == "sz"
    assert get_stock_market("920002") == "bj"
    # 沪基金段（mootdx 历史误判点）
    assert get_stock_market("510300") == "sh"
    assert get_stock_market("500001") == "sh"


# ── mootdx 对齐接口 ────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_reader_factory():
    r = reader()
    assert isinstance(r, StdReader)
    assert r.tdxdir.is_dir()


def test_reader_bad_dir(tmp_path):
    with pytest.raises(FileNotFoundError):
        StdReader(tmp_path)


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_daily():
    r = reader()
    rows = r.daily("600000")
    assert len(rows) > 1000
    assert {"date", "high", "low", "close"} <= set(rows[0])


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_daily_no_symbol_returns_list():
    r = reader()
    syms = r.daily()
    assert isinstance(syms, list)
    assert len(syms) > 5000


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_minute_and_fzline():
    r = reader()
    m5 = r.minute("600000", suffix=5)
    fz = r.fzline("600000")
    assert len(m5) > 100
    assert len(fz) == len(m5)


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_block():
    r = reader()
    d = r.block(group=True)
    assert len(d) > 250
    assert all(isinstance(v, list) for v in d.values())


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_block_by_symbol():
    r = reader()
    names = r.block(symbol="600000")
    assert isinstance(names, list)


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_block_new_combines_all():
    r = reader()
    d = r.block_new(group=True)
    assert len(d) > 500


# ── 增量增强 ────────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_financial():
    r = reader()
    fin = r.financial("600000", period="20260630")
    assert "20260630" in fin
    assert len(fin["20260630"]) == 148


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_periods():
    r = reader()
    ps = r.periods()
    assert len(ps) > 100
    assert ps == sorted(ps)


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_adjust_qfq_changes_close():
    r = reader()
    raw = r.bars("600000", count=200)
    qfq = r.adjust("600000", kind="qfq", count=200)
    assert len(qfq) == len(raw)
    diff = sum(1 for a, b in zip(raw, qfq) if abs(a["close"] - b["close"]) > 1e-9)
    assert diff > 0, "前复权未生效"


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_adjust_none_is_identity():
    r = reader()
    raw = r.bars("600000", count=10)
    none = r.adjust("600000", kind="none", count=10)
    assert raw == none


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_names():
    r = reader()
    assert r.names("600000") == "浦发银行"
    allm = r.names()
    assert len(allm) > 50000


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_industry():
    r = reader()
    assert r.industry("600000") == "T1001"
    assert r.industry("600000", source="sw") == "X500102"
    all_ind = r.industry()
    assert len(all_ind) > 5000


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_base():
    r = reader()
    b = r.base("600000")
    assert b is not None
    assert b["total_assets"] > 1e12


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_fund_blocks():
    r = reader()
    fb = r.fund_blocks()
    assert len(fb) >= 30


@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_bars_units():
    r = reader()
    b = r.bars("600000", count=1)[-1]
    ratio = b["amount"] / (b["volume"] * b["close"])
    assert 0.9 < ratio < 1.1


# ── 未解能力必须显式抛 ────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 vipdoc")
def test_not_supported_methods():
    r = reader()
    with pytest.raises(NotSupported):
        r.formula()
    with pytest.raises(NotSupported):
        r.fund_detail()
    with pytest.raises(NotSupported):
        r.foreign_financial("us")


def test_not_supported_is_not_implemented():
    assert issubclass(NotSupported, NotImplementedError)


# ── to_data ────────────────────────────────────────────────
def test_to_data_without_pandas_raises():
    try:
        import pandas  # noqa: F401
    except ImportError:
        with pytest.raises(ImportError):
            to_data([{"a": 1}])
    else:
        df = to_data([{"a": 1}, {"a": 2}])
        assert df.shape == (2, 1)
