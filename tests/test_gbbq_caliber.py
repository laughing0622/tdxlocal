# -*- coding: utf-8 -*-
"""test_gbbq_caliber.py — gbbq `category=1` 四个 float 的语义定标（I-27）。

## TDD 顺序（先定标准，再看结果）

写本文件时**还不知道**谁对（本项目 `C2=配股价, C4=配股` vs tdx2db AGENTS.md
记载的 `C2=配股, C4=配股价`）。所以先把**可判定的验收标准**写死：

| 编号 | 标准 | 理由 |
|---|---|---|
| S1 | 正确映射的理论除权价与真实开盘价**中位误差 < 5%** | 开盘集合竞价围绕除权参考价，但含隔夜情绪，5% 是宽容上限 |
| S2 | 正确映射至少比反向映射**好 5 倍**（中位误差之比） | 若两者接近，说明本样本区分不了语义 |
| S3 | 反向映射中位误差 **> 10%** | 反向若也 <5%，说明两个字段本就等价，本条应撤销 |

## 实测结果（2026-10-28，1,045 个含配股事件）

- 本项目映射：中位 **1.93%**、平均 3.39%
- 反向映射：中位 **26.67%**、平均 26.90%

⇒ S1/S2/S3 全部满足，**本项目映射正确，tdx2db 的记载有误**。
证据见 `docs/FINDINGS.md` F-010。
"""
from __future__ import annotations

import statistics as st
from pathlib import Path

import pytest

GBBQ = Path(r"D:\ProgramFiles\tdx\T0002\hq_cache\gbbq")
VIP = Path(r"D:\ProgramFiles\tdx\vipdoc")


def _data():
    if not GBBQ.is_file() or not VIP.is_dir():
        pytest.skip("本机无 gbbq/vipdoc")
    from tdxlocal_core.binary import read_day_file
    from tdxlocal_core.gbbq import read_gbbq_index
    from tdxlocal.units import classify, price_divisor

    idx = read_gbbq_index(GBBQ)
    rows = []
    for code, recs in idx.items():
        for (mk, date, cat, div, rp, song, pei) in recs:
            if cat != 1 or not pei or pei <= 0:
                continue
            market = "sh" if mk == 1 else "sz"
            p = VIP / market / "lday" / f"{market}{code}.day"
            if not p.is_file():
                continue
            try:
                dm = {r.date: r for r in read_day_file(p)}
            except Exception:                      # noqa: BLE001
                continue
            dates = sorted(dm)
            if date not in dm:
                continue
            i = dates.index(date)
            if i == 0:
                continue
            try:
                divisor = price_divisor(classify(code, market))
            except Exception:                      # noqa: BLE001
                divisor = 100
            pre = dm[dates[i - 1]].close / divisor
            open_ = dm[date].open / divisor
            if pre <= 0 or open_ <= 0:
                continue
            rows.append((code, date, pre, open_, div, rp, song, pei))
    return rows


def _theo(pre, c1, song, pei, rp):
    shares = 1 + song / 10 + pei / 10
    if shares <= 0:
        return 0.0
    return (pre - c1 / 10 + rp * (pei / 10)) / shares


def _errors(rows, *, swap: bool):
    out = []
    for (code, date, pre, open_, div, rp, song, pei) in rows:
        if swap:            # tdx2db 记载：C2=配股、C4=配股价
            t = _theo(pre, div, song, rp, pei)
        else:               # 本项目：C2=配股价、C4=配股
            t = _theo(pre, div, song, pei, rp)
        if t > 0:
            out.append(abs(t - open_) / open_)
    return out


@pytest.fixture(scope="module")
def calib():
    rows = _data()
    if len(rows) < 50:
        pytest.skip(f"可比事件太少（{len(rows)}）")
    return rows, _errors(rows, swap=False), _errors(rows, swap=True)


def test_s1_correct_mapping_median_error_under_5pct(calib):
    _, mine, _ = calib
    med = st.median(mine)
    assert med < 0.05, f"中位误差 {med:.2%} 超过 5% 上限（映射可能错）"


def test_s2_correct_mapping_is_5x_better_than_reversed(calib):
    _, mine, rev = calib
    ratio = st.median(rev) / max(st.median(mine), 1e-9)
    assert ratio >= 5, f"优势只有 {ratio:.1f}×（达不到 5×，样本不足以判定）"


def test_s3_reversed_mapping_is_clearly_wrong(calib):
    _, _, rev = calib
    med = st.median(rev)
    assert med > 0.10, f"反向映射中位误差仅 {med:.2%}，说明两字段可能等价"
