# -*- coding: utf-8 -*-
"""test_hk_fallback.py — 腾讯港股兜底源。"""
from pathlib import Path

import pytest
import requests

from tdxlocal_core.hk_fallback import fetch_hk_tencent, hk_to_ts_code

HAS_NET = True
try:
    requests.head("https://web.ifzq.gtimg.cn", timeout=5)
except Exception:
    HAS_NET = False


def test_hk_to_ts_code():
    assert hk_to_ts_code("02318") == "02318.HK"
    assert hk_to_ts_code("2318") == "02318.HK"
    assert hk_to_ts_code("0700") == "00700.HK"
    assert hk_to_ts_code("700") == "00700.HK"


@pytest.mark.skipif(not HAS_NET, reason="网络不可达")
def test_fetch_single_request():
    """单请求冒烟：00700 320 日。"""
    rows = fetch_hk_tencent("00700")
    assert len(rows) > 100
    assert {"date", "open", "close", "high", "low", "volume"} <= set(rows[0])
    assert rows[0]["date"].isdigit() and len(rows[0]["date"]) == 8


@pytest.mark.skipif(not HAS_NET, reason="网络不可达")
def test_fetch_new_stock_09607():
    """生产断供标的 09607（新股，新浪缺段）：腾讯必须出数。"""
    rows = fetch_hk_tencent("09607")
    assert 5 <= len(rows) <= 320
    assert rows[0]["date"] >= "20260929"       # 上市日
    for r in rows:
        assert 1.0 < r["close"] < 500.0


@pytest.mark.skipif(not HAS_NET, reason="网络不可达")
def test_fq_semantics():
    """qfq 与 bfq（未复权）都可以请求；两者字段结构一致。"""
    a = fetch_hk_tencent("00700", fq="qfq", days=30)
    b = fetch_hk_tencent("00700", fq="bfq", days=30)
    assert a and b
    assert a[0]["fq"] == "qfq"
    assert b[0]["fq"] == "none"
