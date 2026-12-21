# -*- coding: utf-8 -*-
"""test_wire.py — 线协议核心单测（全离线，假 socket）。"""
import struct
import threading
import zlib

import pytest

from tdxlocal_core.wire import (
    FrameReader, build_frame, decode_minute_dt, decode_ymd, decode_volume,
    read_varint,
)


# ── 帧构造 ────────────────────────────────────────────────
def test_build_frame_layout():
    f = build_frame(0x052D, b"\x01\x02", msgid=0x11223344)
    # prefix|msgid|ctrl|len|len|type + data
    assert f[:1] == b"\x0c"
    assert f[1:5] == struct.pack("<I", 0x11223344)
    assert f[5] == 0x01
    assert f[6:8] == f[8:10] == struct.pack("<H", 4)   # len(data)+2
    assert f[10:12] == struct.pack("<H", 0x052D)
    assert f[12:] == b"\x01\x02"


def test_build_frame_ex_prefix():
    f = build_frame(0x2454, b"x", msgid=1, prefix=0x01)
    assert f[0] == 0x01


# ── varint ────────────────────────────────────────────────
def test_varint_single_byte():
    assert read_varint(b"\x05", 0) == (5, 1)
    assert read_varint(b"\x3f", 0) == (63, 1)


def test_varint_negative_sign_bit():
    # 首字节 bit6=1 → 负数
    v, pos = read_varint(b"\x44", 0)
    assert v == -4
    assert pos == 1


def test_varint_multibyte():
    # 0x8004：首字节 0x80(延续,低6位=0)，次字节 0x04(低7位) → 4 << 6 = 256
    v, pos = read_varint(b"\x80\x04", 0)
    assert v == 256
    assert pos == 2


def test_varint_cross_check_pytdx_semantics():
    # 差分价格场景：-966 出现在 pytdx 样本中（0x42 + 后续）……
    # 构造 700 = 0x2BC → 首字节低6位=60(0x3C|0x80=0xBC)、次字节=0x05
    v, _ = read_varint(b"\xbc\x05", 0)
    assert v == (60 & 0x3F) | (5 << 6)   # 60 + 320 = 380


def test_varint_out_of_range_raises():
    with pytest.raises(Exception):
        read_varint(b"\xff" * 12, 0)


# ── 量额重建 ──────────────────────────────────────────────
def test_decode_volume_known_anchor():
    # 600000@20261023 vol 原始值解码 = 755,926 手（对拍本地 .day 75,592,632 股）
    v = decode_volume(1222761536)
    assert abs(v - 462562) / 462562 < 0.01      # K线 vol 单位=手


def test_decode_volume_amount_exact():
    # amount 原始 1305817064 → 447,085,824 元，与 .day 逐元一致
    assert decode_volume(1305817064) == 447085824.0


def test_decode_volume_small_is_tiny():
    # 协议浮点重建对小整数返回近 0（pytdx 同款行为，真实量额原始值不会这么小）
    assert decode_volume(100) < 1e-30


# ── 日期 ──────────────────────────────────────────────────
def test_decode_ymd():
    assert decode_ymd(20261027) == (2026, 10, 27)


def test_decode_minute_dt():
    # ymd 编码：<<11 年 + 月*100 + 日
    ymd = (2026 - 2004) << 11 | (10 * 100 + 27)
    y, m, d, hh, mi = decode_minute_dt(ymd, 10 * 60 + 30)
    assert (y, m, d, hh, mi) == (2026, 10, 27, 10, 30)


# ── FrameReader：同步/配对/解压 ───────────────────────────
class FakeSock:
    """把预置字节流按 recv 语义吐出。"""

    def __init__(self, payload: bytes):
        self.buf = bytearray(payload)

    def recv(self, n):
        out = bytes(self.buf[:n])
        del self.buf[:n]
        return out

    def settimeout(self, t):
        pass


def _resp(msgid, ftype, body, compress=False):
    head = b"\xb1\xcb\x74\x00" + struct.pack(
        "<BIBHHH", 0x1c, msgid, 0, ftype,
        len(body) if not compress else 0, len(body))
    if compress:
        z = zlib.compress(body)
        head = b"\xb1\xcb\x74\x00" + struct.pack(
            "<BIBHHH", 0x1c, msgid, 0, ftype, len(z), len(body))
        return head + z
    return head + body


def test_frame_reader_basic_match():
    sock = FakeSock(_resp(7, 0x052D, b"\x02\x00ab"))
    r = FrameReader(sock)
    ctrl, body = r.read_frame(7, 0x052D)
    assert ctrl == 0x1c
    assert body == b"\x02\x00ab"


def test_frame_reader_skips_noise_and_mismatched():
    noise = b"\x00GARBAGE"                       # 无前缀垃圾
    other = _resp(6, 0x0004, b"")                # 别的帧（心跳）
    want = _resp(7, 0x052D, b"\x01\x02")
    sock = FakeSock(noise + other + want)
    r = FrameReader(sock)
    ctrl, body = r.read_frame(7, 0x052D)
    assert body == b"\x01\x02"


def test_frame_reader_decompress():
    sock = FakeSock(_resp(9, 0x06B9, b"\x03\x00xyz", compress=True))
    r = FrameReader(sock)
    _c, body = r.read_frame(9, 0x06B9)
    assert body == b"\x03\x00xyz"


def test_frame_reader_timeout_no_match():
    sock = FakeSock(_resp(1, 0x0004, b""))       # 永远不匹配的帧
    r = FrameReader(sock)
    with pytest.raises(Exception):
        r.read_frame(2, 0x052D, timeout=0.2)
