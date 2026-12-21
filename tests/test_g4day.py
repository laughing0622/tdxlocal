# -*- coding: utf-8 -*-
"""test_g4day.py — 官网日线增量包（md1/cod）解码与合并。

样本**测试内合成**（不依赖 tmp/g4day 的真实包），但字段布局来自 2026-10-27
真实包的 4 标的定标（见 `g4day.py` 文档表格）。
"""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path

import pytest

from tdxlocal_core import binary, g4day
from tdxlocal_core.binary import RawDay

MD1 = 512
COD = 150


def _block(*, o=9.56, h=9.87, low=9.53, c=9.82, vol=80_753_036,
           amt=789_322_271.0) -> bytes:
    b = bytearray(MD1)
    struct.pack_into("<d", b, 12, o)
    struct.pack_into("<d", b, 20, h)
    struct.pack_into("<d", b, 28, low)
    struct.pack_into("<d", b, 36, c)
    struct.pack_into("<Q", b, 56, vol)
    struct.pack_into("<d", b, 72, amt)
    return bytes(b)


def _cod(entries: list[tuple[str, int]]) -> bytes:
    out = bytearray()
    for code, seq in entries:
        rec = bytearray(COD)
        rec[0:6] = code.encode().ljust(6, b"\x00")
        struct.pack_into("<H", rec, 32, seq)
        struct.pack_into("<H", rec, 34, 1)
        out += rec
    return bytes(out)


def _make_zip(tmp_path: Path, name: str = "sh251231") -> Path:
    md1 = _block() + _block(o=4.186, h=4.192, low=4.123, c=4.123,
                            vol=1_403_988_759, amt=5_847_854_592.0)
    cod = _cod([("600000", 0), ("510300", 1)])
    p = tmp_path / f"{name}.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr(f"{name}.md1", md1)
        z.writestr(f"{name}.cod", cod)
    return p


# ── 文件名 / 基础解析 ────────────────────────────────────────
def test_date_from_filename():
    assert g4day.date_from_filename("sh261027.md1") == 20261027
    assert g4day.date_from_filename("bj251231.cod") == 20251231
    with pytest.raises(ValueError):
        g4day.date_from_filename("sh26.md1")


def test_read_cod_and_block(tmp_path):
    cod_p = tmp_path / "sh251231.cod"
    md1_p = tmp_path / "sh251231.md1"
    cod_p.write_bytes(_cod([("600000", 0), ("510300", 1)]))
    md1_p.write_bytes(_block() + _block(o=4.186))

    seq = g4day.read_cod(cod_p)
    assert seq == {"600000": 0, "510300": 1}

    o, h, low, c, vol, amt = g4day.read_md1_block(md1_p.read_bytes(), 0)
    assert (o, h, low, c) == (9.56, 9.87, 9.53, 9.82)
    assert vol == 80_753_036
    assert amt == pytest.approx(789_322_271.0)


def test_read_pack_roundtrip(tmp_path):
    cod_p = tmp_path / "sh251231.cod"
    md1_p = tmp_path / "sh251231.md1"
    cod_p.write_bytes(_cod([("600000", 0), ("510300", 1)]))
    md1_p.write_bytes(_block() + _block(o=4.186))

    bars = g4day.read_pack(md1_p, cod_p, "sh")
    assert [b.code for b in bars] == ["510300", "600000"]      # 按代码排序
    assert all(b.date == 20251231 for b in bars)
    m = {b.code: b for b in bars}
    assert m["600000"].close == 9.82 and m["600000"].volume == 80_753_036
    assert m["510300"].as_dict()["ts_code"] == "510300.SH"


def test_zip_read_multi_market(tmp_path):
    p = _make_zip(tmp_path, "sh251231")
    res = g4day.read_g4day_zip(p)
    assert set(res) == {"sh"}
    assert len(res["sh"]) == 2


# ── 合并进 .day ─────────────────────────────────────────────
def _mini_vipdoc(tmp_path: Path) -> Path:
    root = tmp_path / "vipdoc"
    d = root / "sh" / "lday"
    d.mkdir(parents=True)
    # 已有 3 天，缺 20251231
    rows = [
        RawDay(20251229, 950, 970, 940, 960, 1e8, 10_000_000, 0),
        RawDay(20251230, 960, 980, 950, 970, 1.1e8, 11_000_000, 0),
    ]
    (d / "sh600000.day").write_bytes(binary.DAY_STRUCT.pack(
        *[(r.date, r.open, r.high, r.low, r.close, r.amount, r.volume, r.rsv)
          for r in rows][0]))
    (d / "sh600000.day").write_bytes(b"".join(
        binary.DAY_STRUCT.pack(r.date, r.open, r.high, r.low, r.close,
                               r.amount, r.volume, r.rsv) for r in rows))
    return root


def test_merge_appends_missing_day(tmp_path):
    root = _mini_vipdoc(tmp_path)
    bar = g4day.G4DayBar("sh", "600000", 20251231, 9.82, 9.90, 9.75, 9.88,
                         12_000_000, 1.2e8)
    stat = g4day.merge_into_vipdoc([bar], root)
    assert stat == {"updated": 0, "created": 1, "skipped": 0}

    rows = binary.read_day_file(root / "sh" / "lday" / "sh600000.day")
    assert [r.date for r in rows] == [20251229, 20251230, 20251231]
    # g4day 是真实价，写回 .day 要按股票口径 ×100 取整
    assert rows[-1].close == 988
    assert rows[-1].volume == 12_000_000


def test_merge_overwrites_same_day(tmp_path):
    root = _mini_vipdoc(tmp_path)
    bar = g4day.G4DayBar("sh", "600000", 20251230, 9.61, 9.81, 9.51, 9.71,
                         11_500_000, 1.15e8)
    stat = g4day.merge_into_vipdoc([bar], root)
    assert stat["updated"] == 1
    rows = binary.read_day_file(root / "sh" / "lday" / "sh600000.day")
    assert len(rows) == 2 and rows[1].close == 971


def test_merge_skips_unknown_symbol(tmp_path):
    root = _mini_vipdoc(tmp_path)
    bar = g4day.G4DayBar("sh", "999999", 20251231, 1.0, 1.0, 1.0, 1.0, 1, 1.0)
    stat = g4day.merge_into_vipdoc([bar], root)
    assert stat["skipped"] == 1
    assert not (root / "sh" / "lday" / "sh999999.day").exists()


def test_merge_dry_run_does_not_write(tmp_path):
    root = _mini_vipdoc(tmp_path)
    bar = g4day.G4DayBar("sh", "600000", 20251231, 9.82, 9.90, 9.75, 9.88,
                         12_000_000, 1.2e8)
    before = (root / "sh" / "lday" / "sh600000.day").read_bytes()
    stat = g4day.merge_into_vipdoc([bar], root, dry_run=True)
    assert stat["created"] == 1
    assert (root / "sh" / "lday" / "sh600000.day").read_bytes() == before


def test_merge_etf_uses_1000_divisor(tmp_path):
    root = tmp_path / "vipdoc"
    (root / "sh" / "lday").mkdir(parents=True)
    (root / "sh" / "lday" / "sh510300.day").write_bytes(
        binary.DAY_STRUCT.pack(20251230, 4100, 4150, 4050, 4120, 1e8, 1_000_000, 0))
    bar = g4day.G4DayBar("sh", "510300", 20251231, 4.186, 4.192, 4.123, 4.130,
                         1_403_988_759, 5.8e8)
    g4day.merge_into_vipdoc([bar], root)
    rows = binary.read_day_file(root / "sh" / "lday" / "sh510300.day")
    assert rows[-1].close == 4130          # 4.130 × 1000
