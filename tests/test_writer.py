# -*- coding: utf-8 -*-
"""test_writer.py — 写回 `.day/.lc1/.lc5`：编码正确性 + 字节级 round-trip。

round-trip 是解析器最强的回归：读→写→再读必须逐字段相等，任何一侧的
"翻译"（压缩日期 / 成交量溢出）改错都会在这里现形。
"""
from __future__ import annotations

import struct
from pathlib import Path

import pytest

from tdxlocal_core import binary, writer
from tdxlocal_core.binary import RawDay, RawMin

VIP = Path(r"D:\ProgramFiles\tdx\vipdoc")
FIX = Path(__file__).resolve().parent / "fixtures"
MINI = FIX / "mini_vipdoc"


# ── 成交量编码（溢出反向）────────────────────────────────────
def test_encode_volume_passthrough_within_u32():
    assert writer.encode_volume(123) == (123, 0)
    assert writer.encode_volume(0xFFFFFFFF, 65536) == (0xFFFFFFFF, 65536)


def test_encode_volume_overflow_is_inverse_of_restore():
    vol = 7_737_937_085
    raw, rsv = writer.encode_volume(vol)
    assert raw == 77_379_370
    assert (rsv & 0xFFFFFF00) == binary.VOLUME_OVERFLOW_MARK
    assert rsv & 0xFF == 85
    assert binary._restore_volume(raw, rsv) == vol      # noqa: SLF001


def test_encode_volume_rejects_unencodable():
    with pytest.raises(ValueError):
        writer.encode_volume((0xFFFFFFFF + 1) * 100)    # 商超 u32
    with pytest.raises(ValueError):
        writer.encode_volume(-1)


# ── 日线 round-trip ─────────────────────────────────────────
def test_day_roundtrip_real_file(tmp_path):
    src = VIP / "sh" / "lday" / "sh600000.day"
    if not src.is_file():
        pytest.skip("本机无 vipdoc")
    rows = binary.read_day_file(src)
    out = tmp_path / "sh600000.day"
    writer.write_day_file(out, rows)
    assert out.stat().st_size == src.stat().st_size
    assert binary.read_day_file(out) == rows


def test_day_roundtrip_keeps_overflow_compressed(tmp_path):
    """溢出样本：写回后磁盘上必须是压缩值 + 标记，读回来必须还原成真实量。"""
    src = MINI / "vipdoc" / "sh" / "lday" / "sh510050.day"
    rows = binary.read_day_file(src)
    assert rows[0].volume == 7_737_937_085

    out = tmp_path / "sh510050.day"
    writer.write_day_file(out, rows)
    blob = out.read_bytes()
    raw_vol, rsv = struct.unpack_from("<II", blob, 24)
    assert raw_vol == 77_379_370
    assert (rsv & 0xFFFFFF00) == binary.VOLUME_OVERFLOW_MARK
    assert binary.read_day_file(out) == rows


def test_day_write_is_atomic(tmp_path):
    src = MINI / "vipdoc" / "sh" / "lday" / "sh600000.day"
    rows = binary.read_day_file(src)
    out = tmp_path / "sub" / "sh600000.day"
    writer.write_day_file(out, rows)
    assert out.is_file()
    assert not list(out.parent.glob("*.tmp"))           # 无临时残留


def test_day_append_mode(tmp_path):
    src = MINI / "vipdoc" / "sh" / "lday" / "sh600000.day"
    rows = binary.read_day_file(src)
    out = tmp_path / "x.day"
    writer.write_day_file(out, rows[:2])
    writer.write_day_file(out, rows[2:], append=True)
    assert binary.read_day_file(out) == rows


# ── 分钟线 round-trip ───────────────────────────────────────
def test_min_roundtrip_fixture(tmp_path):
    src = MINI / "vipdoc" / "sh" / "minline" / "sh600000.lc1"
    rows = binary.read_min_file(src)
    out = tmp_path / "sh600000.lc1"
    writer.write_min_file(out, rows)
    assert binary.read_min_file(out) == rows


def test_min_roundtrip_real_file(tmp_path):
    src = VIP / "sh" / "fzline" / "sh600000.lc5"
    if not src.is_file():
        pytest.skip("本机无 fzline")
    rows = binary.read_min_file(src)
    out = tmp_path / "sh600000.lc5"
    writer.write_min_file(out, rows)
    assert binary.read_min_file(out) == rows


def test_minute_date_encode_decode_inverse():
    for y, m, d in ((2026, 1, 5), (2010, 12, 31), (2035, 6, 1)):
        raw = binary.encode_minute_date(y, m, d)
        assert binary.decode_minute_date(raw) == (y, m, d)


def test_min_write_accepts_tuple_date(tmp_path):
    rec = RawMin(date_raw=(2026, 1, 5), minute_raw=570, open=10.0, high=10.1,
                 low=9.9, close=10.05, amount=1e6, volume=1000, rsv=0)
    out = tmp_path / "x.lc1"
    writer.write_min_file(out, [rec])
    got = binary.read_min_file(out)
    assert len(got) == 1
    assert binary.decode_minute_date(got[0].date_raw) == (2026, 1, 5)
    assert got[0].close == pytest.approx(10.05)


def test_written_file_size_is_record_aligned(tmp_path):
    rec = RawDay(20260105, 1000, 1010, 990, 1005, 1e6, 1000, 0)
    out = tmp_path / "y.day"
    writer.write_day_file(out, [rec])
    assert out.stat().st_size % binary.RECORD_SIZE == 0
