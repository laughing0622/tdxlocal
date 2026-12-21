# -*- coding: utf-8 -*-
"""test_zhb_pack.py — 盘后包解析器（I-09）。

只用 `data/zhb/` 里的**真实文件**做只读断言（不联网、不写盘）；
文件缺失即 skip——这些是日更产物，不入库。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tdxlocal_core.zhb import ZhbPack

ZH = Path(__file__).resolve().parents[1] / "data" / "zhb"


def _pack() -> ZhbPack:
    if not ZH.is_dir():
        pytest.skip("本机无 data/zhb")
    return ZhbPack(ZH)


def test_stat_has_market_rows():
    rows = _pack().stat()
    if not rows:
        pytest.skip("tdxstat.cfg 缺失或为空")
    assert len(rows) > 1000
    assert isinstance(rows[0], dict)


def test_spblock_parses_index_members():
    blocks = _pack().spblock()
    if not blocks:
        pytest.skip("spblock.dat 缺失")
    assert len(blocks) > 5
    b = blocks[0]
    assert isinstance(b.get("name"), str) and b["name"]
    assert b.get("codes") and all(isinstance(c, str) for c in b["codes"])


def test_zs_registry_maps_name_to_index_code():
    rows = _pack().zs()
    if not rows:
        pytest.skip("tdxzs.cfg 缺失")
    hit = [r for r in rows if str(r.get("index_code", "")).startswith(("880", "881"))]
    assert hit, f"未找到 880/881 段板块指数，样例: {rows[:3]}"
    assert isinstance(hit[0]["name"], str)


def test_bj_more_covers_bj_codes():
    rows = _pack().bj_more()
    if not rows:
        pytest.skip("tdxbjmore.cfg 缺失")
    assert len(rows) > 50
    assert all(len(str(r["code"])) == 6 for r in rows[:20])
