# -*- coding: utf-8 -*-
"""test_panel.py — 内存面板（I-10）：用合成 mini_vipdoc，不碰真实数据。"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("pandas", reason="panel 依赖 pandas（extra: df）")

from tdxlocal_core.panel import market_panel  # noqa: E402

MINI = Path(__file__).resolve().parent / "fixtures" / "mini_vipdoc"


def _panel():
    return market_panel("20260101", "20260131", vipdoc=MINI / "vipdoc")


def test_market_panel_shape_and_columns():
    panel = _panel()
    assert panel, "面板不应为空"
    frame = next(iter(panel.values()))
    for col in ("open", "high", "low", "close", "vol", "amount"):
        assert col in frame.columns, f"缺列 {col}: {list(frame.columns)}"
    dates = list(panel)
    assert dates == sorted(dates)


def test_market_panel_contains_fixture_symbols():
    panel = _panel()
    codes = set()
    for frame in panel.values():
        col = "ts_code" if "ts_code" in frame.columns else "code"
        codes |= set(frame[col].astype(str).unique())
    assert any("600000" in c for c in codes), codes
