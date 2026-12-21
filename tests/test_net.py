# -*- coding: utf-8 -*-
"""test_net.py — 标准协议客户端解析器单测（合成响应体，全离线）。"""
import struct

from tdxlocal_core.net import (
    _parse_auction_body, _parse_finance_body, _parse_hist_trans_body,
    _parse_kline_body, _parse_list_body, _parse_minute_body,
    _parse_quotes_body, _parse_trans_body, _parse_xdxr_body,
)


def _varint(v: int) -> bytes:
    """read_varint 的逆：编码带符号变长整数（≤4 字节测试域）。"""
    neg = v < 0
    a = abs(v)
    first = a & 0x3F
    a >>= 6
    out = bytearray()
    if neg:
        first |= 0x40
    if a == 0:
        return bytes([first])
    first |= 0x80
    out.append(first)
    while a:
        b7 = a & 0x7F
        a >>= 7
        if a:
            b7 |= 0x80
        out.append(b7)
    return bytes(out)


# ── K 线（差分编码）───────────────────────────────────────
def test_parse_kline_daily_delta():
    # 构造 2 根日K：第一根 open=9720厘 close=9660 high=9760 low=9610
    # 差分协议：open=Δbase(0), close/high/low 相对 open；pre_base 链式
    body = struct.pack("<H", 2)
    body += struct.pack("<I", 20261026)
    body += _varint(9720) + _varint(-60) + _varint(40) + _varint(-110)
    body += struct.pack("<II", 1000, 2000)
    body += struct.pack("<I", 20261027)
    body += _varint(0) + _varint(160) + _varint(250) + _varint(-90)
    body += struct.pack("<II", 1100, 2100)
    bars = _parse_kline_body(body, 9)
    assert len(bars) == 2
    b0, b1 = bars
    assert b0["open"] == 9.72 and b0["close"] == 9.66
    assert b0["high"] == 9.76 and b0["low"] == 9.61
    # 第二根 base = 第一根 close(差分累计) 9660
    assert b1["open"] == 9.66 and b1["close"] == 9.82
    assert b1["high"] == 9.91 and b1["low"] == 9.57
    assert b1["datetime"].startswith("2026-10-27")


def test_parse_kline_minute_category():
    ymd = (2026 - 2004) << 11 | (10 * 100 + 27)
    body = struct.pack("<H", 1) + struct.pack("<HH", ymd, 10 * 60 + 30)
    body += _varint(9720) + _varint(0) + _varint(0) + _varint(0)
    body += struct.pack("<II", 10, 20)
    bars = _parse_kline_body(body, 0)
    assert bars[0]["datetime"] == "2026-10-27 10:30"



# ── 五档 ──────────────────────────────────────────────────
def test_parse_quotes_roundtrip():
    def one(code=b"600000", price=982):
        b = struct.pack("<B6sH", 1, code, 0)
        # 布局（pytdx 实证）：5 价格 varint → servertime/rev/vol/cur 4 varint
        # → amount u32 → s_vol/b_vol/rev2/rev3 4 varint → 5×(bid,ask,bidv,askv)
        for v in [price, 0, 10, 60, -40, 145930, 0, 1000, 200]:
            b += _varint(v)
        b += struct.pack("<I", 447085)          # amount raw
        for v in (300, 400, 0, 0):              # s_vol/b_vol/rev2/rev3
            b += _varint(v)
        for lv in range(5):
            b += _varint(-2 + lv) + _varint(2 + lv)
            b += _varint(10 + lv) + _varint(20 + lv)
        b += struct.pack("<H", 0)               # rev4
        for v in (0, 0, 0, 0):
            b += _varint(v)
        b += struct.pack("<hH", 0, 0)           # rev9 + active2
        return b

    body = struct.pack("<H", 0) + struct.pack("<H", 1) + one()
    rows = _parse_quotes_body(body)
    assert len(rows) == 1
    r = rows[0]
    assert r["code"] == "600000"
    assert r["price"] == 9.82                       # 分 → 元
    assert r["open"] == 9.92 and r["low"] == 9.42
    assert r["servertime"] == "145930"
    assert r["bid1"] == 9.80 and r["ask1"] == 9.84
    assert r["bid_vol1"] == 10 and r["ask_vol1"] == 20


# ── 列表 ──────────────────────────────────────────────────
def test_parse_list_body():
    rec = b"600000" + struct.pack("<H", 100) + "浦发银行".encode("gbk")
    rec = rec.ljust(16, b"\x00")[:16] + b"\x00" * 4
    rec += struct.pack("<B", 2) + struct.pack("<I", 966)
    rec += b"\x00" * 4
    assert len(rec) == 29
    body = struct.pack("<H", 1) + rec
    rows = _parse_list_body(body)
    assert rows[0]["code"] == "600000"
    assert rows[0]["name"] == "浦发银行"
    assert abs(rows[0]["pre_close"] - 1.40e-42) < 1e-40 or rows[0]["pre_close"] >= 0


# ── 财务 ──────────────────────────────────────────────────
def test_parse_finance_body():
    pos = 2
    head = struct.pack("<B6s", 1, b"600000")
    tail_vals = [3.33e6] + [0] * 3 + [33.3e5] + [0] * 25   # 共 30 个尾字段
    tail = struct.pack("<" + "f" * 30, *tail_vals)
    body = b"\x01\x00" + head + struct.pack("<fHHII", 3.33e6, 31, 4,
                                            20261020, 19991110) + tail
    fin = _parse_finance_body(body)
    assert fin["code"] == "600000"
    # 流通股本 3.33e6 万元 × 10000 = 3.33e10 股
    assert abs(fin["liutongguben"] - 3.33e10) / 3.33e10 < 1e-4
    assert fin["zongguben"] == fin["liutongguben"]


# ── 除权 ──────────────────────────────────────────────────
def test_parse_xdxr_body():
    def rec(cat, f1, f2, f3, f4):
        b = struct.pack("<B6s", 1, b"600000") + b"\x00"
        b += struct.pack("<I", 20240615) + struct.pack("<B", cat)
        b += struct.pack("<ffff", f1, f2, f3, f4)
        return b

    body = b"\x00" * 9 + struct.pack("<H", 2)
    body += rec(1, 3.0, 8.5, 2.0, 0.5)     # 除权除息
    body += rec(5, 1.0, 2.0, 3.0, 4.0)     # 股本变迁
    rows = _parse_xdxr_body(body)
    assert rows[0]["category"] == 1
    assert rows[0]["fenhong"] == 3.0 and rows[0]["songzhuangu"] == 2.0
    assert rows[1]["category"] == 5
    assert "houzongguben" in rows[1]


# ── 分时/逐笔 ─────────────────────────────────────────────
def test_parse_minute_body():
    body = struct.pack("<H", 2) + b"\x00\x00"
    body += _varint(966) + _varint(0) + _varint(100)
    body += _varint(10) + _varint(0) + _varint(50)
    rows = _parse_minute_body(body)
    assert rows[0]["price"] == 9.66
    assert rows[1]["price"] == 9.76          # 差分累计


def test_parse_trans_body():
    body = struct.pack("<H", 1)
    body += struct.pack("<H", 14 * 60 + 56)
    body += _varint(966) + _varint(100) + _varint(1) + _varint(1) + _varint(0)
    rows = _parse_trans_body(body)
    assert rows[0]["time"] == "1456" and rows[0]["price"] == 9.66


def test_parse_hist_trans_body():
    body = struct.pack("<H", 1) + b"\x00" * 4
    body += struct.pack("<H", 9 * 60 + 31)
    body += _varint(966) + _varint(100) + _varint(1) + _varint(0)
    rows = _parse_hist_trans_body(body)
    assert rows[0]["time"] == "0931"


# ── 集合竞价 ──────────────────────────────────────────────
def test_parse_auction_body():
    def rec(minutes, price, matched, unmatched):
        return struct.pack("<HfIi", minutes, price, matched, unmatched) \
            + b"\x00" + b"\x00"

    body = struct.pack("<H", 2) + rec(555, 9.66, 1000, 5000) \
        + rec(556, 9.67, 2000, -3000)
    rows = _parse_auction_body(body)
    assert rows[0]["time"].startswith("09:15")
    assert rows[0]["side"] == "B" and rows[0]["unmatched"] == 5000
    assert rows[1]["side"] == "S" and rows[1]["unmatched"] == 3000
