"""test_binary.py — 字节解析（R1）。

用真实文件的已知值锚定；同时验证「分钟线日期不能按日线解」这个坑。
"""
import struct

import pytest

from tdxlocal_core.binary import (
    DAY_STRUCT, MIN_STRUCT, RECORD_SIZE, TdxFormatError,
    decode_minute_date, decode_minute_time, probe_day_file, probe_min_file,
    read_day_file, read_min_file,
)


def _write_day(tmp_path, records, tail=b""):
    p = tmp_path / "sh600000.day"
    blob = b"".join(DAY_STRUCT.pack(*r) for r in records) + tail
    p.write_bytes(blob)
    return p


def _write_min(tmp_path, records, tail=b""):
    p = tmp_path / "sh600000.lc5"
    blob = b"".join(MIN_STRUCT.pack(*r) for r in records) + tail
    p.write_bytes(blob)
    return p


# ── 结构常量 ──────────────────────────────────────────────────────
def test_record_size_is_32():
    assert DAY_STRUCT.size == 32
    assert MIN_STRUCT.size == 32
    assert RECORD_SIZE == 32


# ── 日线 ─────────────────────────────────────────────────────────
def test_read_day_file_roundtrip(tmp_path):
    recs = [
        (20261019, 972, 984, 965, 978, 528_825_856.0, 54_074_699, 0),
        (20261021, 972, 976, 961, 966, 447_085_824.0, 46_256_249, 0),
    ]
    p = _write_day(tmp_path, recs)
    rows = read_day_file(p)
    assert len(rows) == 2
    assert rows[-1].date == 20261021
    assert rows[-1].close == 966
    assert rows[-1].amount == pytest.approx(447_085_824.0)
    assert rows[-1].volume == 46_256_249


def test_read_day_file_tail_truncated_by_default(tmp_path):
    """尾部残余字节默认截断，不抛错。"""
    p = _write_day(tmp_path, [(20261021, 972, 976, 961, 966, 1.0, 2, 0)], tail=b"\x00" * 5)
    rows = read_day_file(p)
    assert len(rows) == 1


def test_read_day_file_tail_strict_raises(tmp_path):
    """strict=True 时残余字节必须报错，不静默丢。"""
    p = _write_day(tmp_path, [(20261021, 972, 976, 961, 966, 1.0, 2, 0)], tail=b"\x00" * 5)
    with pytest.raises(TdxFormatError):
        read_day_file(p, strict=True)


def test_read_day_file_missing_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_day_file(tmp_path / "nope.day")


# ── 分钟线日期解码（核心坑）─────────────────────────────────────
def test_decode_minute_date_known_value():
    """43937 → 2025-09-29（实测 sh600000.lc5 首条）。"""
    assert decode_minute_date(43937) == (2025, 9, 29)


def test_decode_minute_date_last_record():
    """45887 → 2026-08-31（实测末条，也是全库冻结日）。"""
    assert decode_minute_date(45887) == (2026, 8, 31)


def test_decode_minute_time():
    assert decode_minute_time(575) == (9, 35)
    assert decode_minute_time(900) == (15, 0)


def test_minute_date_is_not_yyyymmdd():
    """分钟线用日线格式去解会得到非法日期 —— 这是必须显式验证的陷阱。"""
    d = 43937
    # 若按日线 YYYYMMDD 理解，43937 → "0004-39-37"，月/日均非法
    y, m, dd = d // 10000, d // 100 % 100, d % 100
    assert m > 12 or dd > 31, "该值按 YYYYMMDD 解必须是非法的，证明两种格式不同"
    # 正确解法则合法
    y2, m2, d2 = decode_minute_date(d)
    assert 1 <= m2 <= 12 and 1 <= d2 <= 31


def test_read_min_file_prices_are_real_values(tmp_path):
    """分钟线价格字段是 f32 真实值，不需要倍率。"""
    recs = [(45887, 900, 9.11, 9.16, 9.10, 9.16, 83_921_648.0, 9_166_600, 0)]
    p = _write_min(tmp_path, recs)
    rows = read_min_file(p)
    assert len(rows) == 1
    assert rows[0].close == pytest.approx(9.16, abs=1e-4)
    assert rows[0].volume == 9_166_600


# ── probe（只读首尾，用于全市场普查）───────────────────────────
def test_probe_day_file(tmp_path):
    recs = [
        (19991110, 2950, 2980, 2700, 2775, 1.0, 2, 0),
        (20261021, 972, 976, 961, 966, 1.0, 2, 0),
    ]
    p = _write_day(tmp_path, recs)
    pr = probe_day_file(p)
    assert pr.records == 2
    assert pr.tail_bytes == 0
    assert pr.first_date == 19991110
    assert pr.last_date == 20261021


def test_probe_min_file_decodes_dates(tmp_path):
    """probe_min_file 返回的必须是解码后的 YYYYMMDD，而不是原始 u16。"""
    recs = [(43937, 575, 1.0, 1.0, 1.0, 1.0, 1.0, 1, 0),
            (45887, 900, 1.0, 1.0, 1.0, 1.0, 1.0, 1, 0)]
    p = _write_min(tmp_path, recs)
    pr = probe_min_file(p)
    assert pr.first_date == 20250929
    assert pr.last_date == 20260831


def test_probe_empty_file(tmp_path):
    p = tmp_path / "empty.day"
    p.write_bytes(b"")
    pr = probe_day_file(p)
    assert pr.is_empty
    assert pr.records == 0


# ── I-26 分钟线整数价格变体（u32/100）──────────────────────
def _int_recs():
    """整数布局：<HHIIIIfII（OHLC 是 u32，÷100 才是元）。"""
    return [(45161, 570, 1000, 1005, 998, 1002, 1_000_000.0, 1000, 0),
            (45161, 571, 1002, 1006, 1000, 1004, 900_000.0, 900, 0)]


def test_min_int_format_autodetect(tmp_path):
    p = tmp_path / "sh600000.lc1"
    p.write_bytes(b"".join(
        struct.pack("<HHIIIIfII", *r) for r in _int_recs()))
    rows = read_min_file(p)                      # auto
    assert len(rows) == 2
    assert rows[0].close == pytest.approx(10.02)
    assert rows[0].open == pytest.approx(10.00)


def test_min_int_forced_float_gives_garbage(tmp_path):
    """反例：用浮点布局硬解整数文件会得到 1e-40 量级垃圾（探测的必要性）。"""
    p = tmp_path / "x.lc1"
    p.write_bytes(b"".join(
        struct.pack("<HHIIIIfII", *r) for r in _int_recs()))
    bad = read_min_file(p, fmt="float")
    assert bad[0].close < 1e-20


def test_min_float_still_detected(tmp_path):
    p = tmp_path / "y.lc1"
    p.write_bytes(MIN_STRUCT.pack(45161, 570, 10.0, 10.05, 9.98, 10.02,
                                  1e6, 1000, 0))
    rows = read_min_file(p)
    assert rows[0].close == pytest.approx(10.02)
