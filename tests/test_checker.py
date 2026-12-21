"""test_checker.py — 判据编排与三层门禁（Q1b 接线）。

重点：Q1b 必须进 SymbolReport / BatchReport，并参与 gate 核心判据；
注入 Q1b FAIL 时整批不得进 validated。
"""
import pytest

from tdxlocal_core.binary import RawDay
from tdxlocal.checker import BatchReport, check_symbol
from tdxlocal.quality import Status
from tdxlocal.units import AssetClass


def R(date, o, h, l, c, amt, vol):
    return RawDay(date=date, open=o, high=h, low=l, close=c,
                  amount=amt, volume=vol, rsv=0)


def stock(date, o, h, l, c, amt, vol):
    return R(date, int(o * 100), int(h * 100), int(l * 100), int(c * 100), amt, vol)


def test_check_symbol_includes_q1b():
    rows = [stock(20261021, 9.72, 9.76, 9.61, 9.66, 447_085_824.0, 46_256_249)]
    rep = check_symbol("600000", "sh", AssetClass.STOCK, rows)
    assert "Q1" in rep.checks
    assert "Q1b" in rep.checks
    assert rep.checks["Q1b"].status is Status.PASS
    assert rep.checks["Q1"].status is Status.PASS


def test_batch_report_gate_counts_q1b_as_core():
    """Q1b FAIL（倍数 1000）⇒ gate 停在 raw，且 to_json 含 Q1b 条目。"""
    bad = stock(20261021, 9.72, 9.76, 9.61, 9.66, 447_085_824.0 * 1000, 46_256_249)
    rep = check_symbol("600000", "sh", AssetClass.STOCK, [bad])
    batch = BatchReport(as_of=20261021, vipdoc_mtime="test")
    batch.symbols["600000"] = rep
    layer, reason = batch.gate()
    assert layer == "raw"
    assert "Q1b" in reason
    js = batch.to_json()
    assert "Q1b" in js["checks"]
    assert js["checks"]["Q1b"]["status"] == "FAIL"


def test_batch_report_clean_symbol_reaches_validated():
    """干净标的：Q1/Q1b/Q2/Q3 过 ⇒ 因 Q6 未执行停在 validated（不得进 curated）。"""
    rows = [stock(20261001 + i, 9.7, 9.8, 9.6, 9.7, 4.4e8, 4.6e7) for i in range(3)]
    rep = check_symbol("600000", "sh", AssetClass.STOCK, rows)
    batch = BatchReport(as_of=20261003, vipdoc_mtime="test")
    batch.symbols["600000"] = rep
    layer, reason = batch.gate()
    assert layer == "validated"
