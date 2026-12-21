"""test_financial.py — gpcw 财务表结构解析。

用真实文件长度等式与已知槽位锚定；网络相关（字段定名）不在单测内。
"""
import json
import struct
from pathlib import Path

import pytest

from tdxlocal_core.financial import (
    IDX_SIZE, IDX_START, list_periods, load_field_map, read_gpcw,
)

CW = Path(r"D:\ProgramFiles\tdx\vipdoc\cw")
HAS_REAL = (CW / "gpcw20260630.dat").is_file()


def _make_gpcw(tmp_path, date=20260630, records=None, nfields=584):
    """构造一个最小合法 gpcw 文件。"""
    records = records or {"000001": [1.5] * nfields, "600000": [2.5] * nfields}
    count = len(records)
    rec_size = nfields * 4
    header = struct.pack("<HIIHI", 1, date, count, 11, rec_size) + b"\x00" * 4
    assert len(header) == IDX_START
    idx = b""
    data = b""
    base = IDX_START + count * IDX_SIZE
    for i, (code, vals) in enumerate(records.items()):
        off = base + i * rec_size
        idx += code.encode() + b"\x00" + struct.pack("<I", off)
        data += struct.pack(f"<{nfields}f", *vals)
    p = tmp_path / f"gpcw{date}.dat"
    p.write_bytes(header + idx + data)
    return p


# ── 结构解析 ─────────────────────────────────────────────────────
def test_read_minimal_file(tmp_path):
    p = _make_gpcw(tmp_path)
    gp = read_gpcw(p, with_field_map=False)
    assert gp.period == 20260630
    assert set(gp.rows) == {"000001", "600000"}
    assert len(gp.rows["000001"]) == 584
    assert gp.rows["000001"][0] == pytest.approx(1.5)


def test_get_by_slot(tmp_path):
    p = _make_gpcw(tmp_path, records={"000001": [float(i) for i in range(584)]})
    gp = read_gpcw(p, with_field_map=False)
    assert gp.get("000001", 39) == pytest.approx(39.0)
    assert gp.get("000001", 9999) is None      # 越界返回 None
    assert gp.get("999999", 0) is None         # 无此代码返回 None


def test_bad_code_skipped(tmp_path):
    """索引里出现非数字代码 ⇒ 跳过，不崩。"""
    p = _make_gpcw(tmp_path)
    blob = bytearray(p.read_bytes())
    blob[IDX_START:IDX_START + 6] = b"ABCDEF"   # 破坏第一个代码
    p.write_bytes(bytes(blob))
    gp = read_gpcw(p, with_field_map=False)
    assert "000001" not in gp.rows
    assert "600000" in gp.rows


def test_truncated_file_raises(tmp_path):
    p = tmp_path / "gpcw20260630.dat"
    p.write_bytes(b"\x01\x00")
    with pytest.raises(ValueError):
        read_gpcw(p)


def test_list_periods(tmp_path):
    """文件名的期号解析与升序（小文件不算"可用期"，见 test_data_contract）。"""
    for d in (20231231, 20240630, 20251231):
        _make_gpcw(tmp_path, date=d, records={"000001": [1.0] * 4}, nfields=4)
    assert list_periods(tmp_path, min_bytes=0) == [20231231, 20240630, 20251231]
    assert list_periods(tmp_path) == []          # 默认只认有数据的期


# ── 字段映射 ─────────────────────────────────────────────────────
def test_field_map_loads():
    m = load_field_map()
    if not m:
        pytest.skip("gpcw_field_map.json 不存在")
    # 已知确认的槽位（三重验证 + 无歧义）
    assert m.get(39) == "balancesheet.total_assets"
    assert m.get(1) == "fina_indicator.eps"
    assert m.get(3) == "fina_indicator.bps"
    # 规模：2026-10 扩充后应有 100+ 个字段
    assert len(m) >= 100, f"字段数仅 {len(m)}"


def test_field_map_no_duplicate_field():
    """同一 ts 字段不得占用多个槽位（去重后必须成立）。"""
    from collections import Counter
    m = load_field_map()
    if not m:
        pytest.skip("gpcw_field_map.json 不存在")
    dup = {f: c for f, c in Counter(m.values()).items() if c > 1}
    assert not dup, f"重复占用: {dup}"


def test_field_map_rejects_low_votes(tmp_path):
    p = tmp_path / "map.json"
    p.write_text(json.dumps({
        "confirmed": {
            "1": {"field": "a", "votes": 3},
            "2": {"field": "b", "votes": 1},
        }
    }), encoding="utf-8")
    m = load_field_map(p)
    assert 1 in m
    assert 2 not in m          # votes=1 不收


# ── 真实文件（存在则跑）────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 gpcw 文件")
def test_real_file_length_identity():
    """核心判据：header + 索引 + 数据 == 文件长度（差值必须为 0）。"""
    p = CW / "gpcw20260630.dat"
    blob = p.read_bytes()
    count = struct.unpack_from("<I", blob, 6)[0]
    rec_size = struct.unpack_from("<I", blob, 12)[0]
    expected = IDX_START + count * IDX_SIZE + count * rec_size
    assert expected == len(blob)


@pytest.mark.skipif(not HAS_REAL, reason="本机无 gpcw 文件")
def test_real_file_parses_and_matches_tushare_anchor():
    """用已知锚点：000001 总资产在 2026-06-30 约 6.03 万亿元。"""
    gp = read_gpcw(CW / "gpcw20260630.dat")
    assert len(gp.rows) > 5000
    total_assets = gp.get_named("000001", "balancesheet.total_assets")
    if total_assets is None:
        pytest.skip("字段映射未加载")
    # 允许 5% 误差（不同期口径）
    assert 5.5e12 < total_assets < 6.5e12, f"total_assets={total_assets:,.0f}"
