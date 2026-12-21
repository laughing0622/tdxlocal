# -*- coding: utf-8 -*-
"""test_exhq.py — 扩展行情客户端单测（合成响应体，全离线）+ zhb/hk/fundnav/alerts/extern/cyq。"""
import struct

import pytest

from tdxlocal_core.exhq import (
    _parse_ex_bars, _parse_ex_minute, _parse_ex_quote,
)
from tdxlocal_core.zhb import (
    parse_spblock, parse_tdxbjmore, parse_tdxbk, parse_tdxstat,
    parse_tdxstat2, parse_tdxzs, parse_xgsg, sp_code_to_ts,
)


# ── ExHq K 线（定长浮点）──────────────────────────────────
def test_parse_ex_bars_daily():
    body = b"\x00" * 18 + struct.pack("<H", 1)
    body += struct.pack("<I", 20261027)
    body += struct.pack("<ffffIIf", 384.0, 386.0, 383.0, 385.2,
                        0, 176, 385.2)
    body += struct.pack("<f", 52.7e6)
    bars = _parse_ex_bars(body, 9)
    assert bars[0]["datetime"] == "2026-10-27 15:00"
    assert bars[0]["open"] == 384.0
    assert bars[0]["close"] == pytest.approx(385.2, abs=1e-3)   # f32
    assert bars[0]["vol"] == 176            # 万股原始口径（hk.py 层 ×10000）


# ── ExHq 五档 ─────────────────────────────────────────────
def test_parse_ex_quote_single():
    body = struct.pack("<B9s", 31, b"00700") + b"\x00" * 4
    ints9 = [0, 0, 1000000, 5000, 0, 100, 200, 0, 0]
    vals = ([380.0, 384.0, 386.0, 383.0, 385.2] + ints9
            + [385.0] * 5 + [100] * 5 + [385.4] * 5 + [200] * 5)
    body += struct.pack("<" + "fffffIIIIIIIIIfffffIIIIIfffffIIIII", *vals)
    rows = _parse_ex_quote(body)
    assert rows[0]["code"] == "00700"
    assert rows[0]["price"] == pytest.approx(385.2, abs=1e-3)
    assert rows[0]["bid1"] == pytest.approx(385.0, abs=1e-3)
    assert rows[0]["ask1"] == pytest.approx(385.4, abs=1e-3)


# ── ExHq 分时 ─────────────────────────────────────────────
def test_parse_ex_minute():
    body = struct.pack("<B9sH", 31, b"00700", 1)
    body += struct.pack("<HffII", 570, 385.2, 385.0, 1000, 385000)
    rows = _parse_ex_minute(body)
    assert rows[0]["time"] == "09:30"
    assert rows[0]["price"] == pytest.approx(385.2, abs=1e-3)


# ── zhb 解析器 ────────────────────────────────────────────
def _gbk(s: str) -> bytes:
    return s.encode("gbk")


def test_parse_tdxstat_real_shape():
    # 字段布局来自 injoyai 核验（下标 0 基 35 列）
    f = ["1", "600519", "-0.5705", "20.72", "20261026", "3", "1.12",
         "", "", "20.5003", "3.85"] + [""] * 17 + \
        ["7.39", "4.05", "0.06", "", "", "1.89", "", "4.81"]
    # 保证 31 个字段够解析器取到 30
    f += [""] * 10
    f[18], f[20], f[21] = "7.39", "4.05", "0.06"
    f[28], f[30] = "1.89", "4.81"
    data = _gbk("|".join(f) + "\r\n")
    rows = parse_tdxstat(data)
    r = rows[0]
    assert r["code"] == "600519" and r["trade_date"] == "20261026"
    assert r["pe_ttm"] == 20.72 and r["dv_ratio"] == 3.85
    assert r["chg_5d"] == 1.89 and r["chg_10d"] == 4.81
    assert r["chg_20d"] == 7.39 and r["chg_ytd"] == 0.06


def test_parse_tdxstat2():
    f = ["1", "600519", "20261026", "557428.79", "", "555000.11"] + \
        [""] * 7 + ["881130", "", "", "31.39", "1539.98", "1151.01"]
    f += [""] * 3
    rows = parse_tdxstat2(_gbk("|".join(f)))
    r = rows[0]
    assert r["amount"] == pytest.approx(5.5742879e9, rel=1e-4)
    assert r["block_index"] == "881130"
    assert r["high_52w"] == 1539.98 and r["ipo_price"] == 31.39


def test_parse_spblock_docstring_sample():
    data = _gbk("#中证2000\r\n1600000\r\n0000014\r\n#融资融券\r\n1000519\r\n")
    blocks = parse_spblock(data)
    assert [b["name"] for b in blocks] == ["中证2000", "融资融券"]
    assert blocks[0]["codes"] == ["1600000", "0000014"]


def test_sp_code_to_ts():
    assert sp_code_to_ts("1600000") == "600000.SH"
    assert sp_code_to_ts("0000011") == "000011.SZ"
    assert sp_code_to_ts("2920000") == "920000.BJ"


def test_parse_xgsg():
    f = ["1", "688827", "20261029", "21.60"] + [""] * 10 + ["钶锐锶"] + [""]
    rows = parse_xgsg(_gbk("|".join(f)))
    assert rows[0]["name"] == "钶锐锶"
    assert rows[0]["ts_code"] == "688827.SH"
    assert rows[0]["issue_price"] == 21.60


def test_parse_tdxzs_and_bk_and_bjmore():
    zs = parse_tdxzs(_gbk("轮动趋势|880081|5|2|0|轮动趋势\r\n"))
    assert zs[0]["index_code"] == "880081"
    bk = parse_tdxbk(_gbk("1|锂电池|锂电池概念|0\r\n"))
    assert bk[0] == {"short": "锂电池", "full": "锂电池概念"}
    bj = parse_tdxbjmore(_gbk("44|920000|2|安徽凤凰|1|\r\n"))
    assert bj[0]["name"] == "安徽凤凰"
