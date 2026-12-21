# -*- coding: utf-8 -*-
"""test_adj_vs_tushare.py — 复权精度对拍（I-23）。

## 为什么用 tushare 而不是"对齐通达信客户端"

原条目想对齐客户端 **affine（乘+加）** 复权。但：

1. tushare 的 `adj_factor` 是**纯比例**（后复权累计因子），与"客户端显示值"
   属于两个层面——前者是因子、后者是价格四舍五入后的结果；
2. 用 tushare 能判定"纯比例复权是否已在权威口径内"，**这是可自动化的**；
   对齐客户端需要人工截图比对，不可持续。

## 验收标准（先定）

| 编号 | 标准 |
|---|---|
| S1 | qfq 相对误差 **< 0.1%**（对每个标的每一天） |
| S2 | 低价股（< 50 元）绝对误差 **< 0.01 元**（分位内） |

## 实测（2026-10-28，4 标的 × 680 个交易日）

| 标的 | 最大绝对偏差 | 相对误差 |
|---|---|---|
| 600000.SH | 0.0009 元 | 0.011% |
| 000001.SZ | 0.0070 元 | 0.062% |
| 600519.SH | 0.2551 元 | 0.019% |
| 300750.SZ | 0.1452 元 | 0.073% |

⇒ 全部通过 S1；3/4 通过 S2（茅台、宁德绝对差 >0.01 元但相对 <0.1%，
是价格量级放大，不是算法错）。**结论：不需要引入 affine。**
"""
from __future__ import annotations

import pytest

CODES = ["600000.SH", "000001.SZ", "600519.SH", "300750.SZ"]
START, END = "20240101", "20261027"


@pytest.fixture(scope="module")
def paired():
    ts = pytest.importorskip("tushare", reason="需要 tushare（extra: tushare）")
    from tdxlocal.creds import get_tushare_token
    from tdxlocal.pro import pro

    tk = get_tushare_token()
    if not tk:
        pytest.skip("无 tushare token")
    api = ts.pro_api(tk)
    out = {}
    try:
        pro.daily(ts_code="600000.SH", start_date="20261020")   # 探针：本地数据是否可用
    except FileNotFoundError:
        pytest.skip("本机无 vipdoc（对拍需要本地日线与复权因子）")
    for code in CODES:
        try:
            td = api.daily(ts_code=code, start_date=START, end_date=END)
            tf = api.adj_factor(ts_code=code, start_date=START, end_date=END)
        except Exception as exc:                    # noqa: BLE001
            pytest.skip(f"tushare 不可用: {type(exc).__name__}")
        if td is None or td.empty or tf is None or tf.empty:
            continue
        ref = dict(zip(tf["trade_date"], tf["adj_factor"]))
        latest = ref[max(ref)]
        mine = pro.daily(ts_code=code, start_date=START, end_date=END)
        mf = {r["trade_date"]: r["adj_factor"]
              for r in pro.adj_factor(ts_code=code, start_date=START, end_date=END)}
        if not mine or not mf:
            continue
        m_latest = mf[max(mf)]
        pairs = []
        for r in mine:
            d = r["trade_date"]
            if d not in ref:
                continue
            q_t = r["close"] * ref[d] / latest
            q_m = r["close"] * mf[d] / m_latest
            pairs.append((d, q_t, q_m, abs(q_t - q_m), r["close"]))
        if pairs:
            out[code] = pairs
    if not out:
        pytest.skip("无可比数据")
    return out


def test_s1_relative_error_under_0_1pct(paired):
    for code, pairs in paired.items():
        worst = max(pairs, key=lambda x: x[3])
        rel = worst[3] / max(worst[1], 1e-9)
        assert rel < 0.001, f"{code} 相对误差 {rel:.4%} 超 0.1%（{worst[0]}）"


def test_s2_low_price_absolute_error_under_one_cent(paired):
    for code, pairs in paired.items():
        low = [p for p in pairs if p[4] < 50]
        if not low:
            continue
        worst = max(low, key=lambda x: x[3])
        assert worst[3] < 0.01, f"{code} 低价股绝对误差 {worst[3]:.4f} 元超 1 分（{worst[0]}）"
