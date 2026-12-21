"""test_dbf.py — dBASE 解析 + base.dbf 语义层。

重点验证：
  1. dBASE 头/字段描述符解析
  2. **五个拼音名与实测语义不符的字段**（SHLY/JLY/ZYLY/BTSY/ZGG）
  3. 千元 → 元的换算
  4. 真实文件锚点
"""
import struct
from pathlib import Path

import pytest

from tdxlocal_core.dbf import FIELD_MAP, NO_SCALE, read_base_dbf, read_dbf

HQ = Path(r"D:\ProgramFiles\tdx\T0002\hq_cache")
HAS_REAL = (HQ / "base.dbf").is_file()


def _mk_dbf(path, fields, records, version=0x03):
    """构造最小 dBASE 文件。fields=[(name,type,len,dec)]，records=[[values]]"""
    hdr_len = 32 + 32 * len(fields) + 1
    rec_len = 1 + sum(f[2] for f in fields)
    h = bytearray(32)
    h[0] = version
    h[1], h[2], h[3] = 126, 10, 14
    struct.pack_into("<I", h, 4, len(records))
    struct.pack_into("<H", h, 8, hdr_len)
    struct.pack_into("<H", h, 10, rec_len)
    body = bytearray()
    off = 1
    for (n, t, l, d) in fields:
        f = bytearray(32)
        nb = n.encode()[:11]
        f[:len(nb)] = nb
        f[11] = ord(t)
        struct.pack_into("<I", f, 12, off)
        f[16] = l
        f[17] = d
        body += f
        off += l
    body += b"\x0d"
    data = bytearray()
    for rec in records:
        data += b" "
        for (n, t, l, d), v in zip(fields, rec):
            s = str(v).encode("gbk")[:l]
            data += s + b" " * (l - len(s))
    path.write_bytes(bytes(h) + bytes(body) + bytes(data))
    return path


# ── dBASE 基础 ──────────────────────────────────────────────────
def test_read_dbf_header_and_fields(tmp_path):
    p = tmp_path / "t.dbf"
    _mk_dbf(p, [("CODE", "C", 6, 0), ("VAL", "N", 10, 2)],
            [["000001", "123.45"], ["600000", "9.99"]])
    t = read_dbf(p)
    assert t.version == 0x03
    assert t.updated == "2026-10-14"
    assert t.n_records == 2
    assert [f.name for f in t.fields] == ["CODE", "VAL"]
    rows = t.rows()
    assert rows[0]["CODE"] == "000001"
    assert rows[0]["VAL"] == "123.45"


def test_read_dbf_deleted_flag(tmp_path):
    p = tmp_path / "t.dbf"
    _mk_dbf(p, [("CODE", "C", 6, 0)], [["000001"], ["600000"]])
    t0 = read_dbf(p)
    blob = bytearray(p.read_bytes())
    blob[t0.header_len + t0.record_len] = ord("*")
    p.write_bytes(bytes(blob))
    t = read_dbf(p)
    assert t._deleted[0] is False
    assert t._deleted[1] is True


def test_read_dbf_too_short(tmp_path):
    p = tmp_path / "t.dbf"
    p.write_bytes(b"short")
    with pytest.raises(ValueError):
        read_dbf(p)


# ── base.dbf 语义层 ──────────────────────────────────────────────
def test_field_map_covers_five_traps():
    """五个拼音名与实测语义不符的字段，映射必须按实测。"""
    assert FIELD_MAP["SHLY"] == "net_income"
    assert FIELD_MAP["JLY"] == "net_income_attr"
    assert FIELD_MAP["ZYLY"] == "oper_cost"
    assert FIELD_MAP["BTSY"] == "ocf"
    assert FIELD_MAP["ZGG"] == "dt_eps"


def test_no_scale_fields():
    assert "TZMGJZ" in NO_SCALE
    assert "ZGG" in NO_SCALE
    assert "ZZC" not in NO_SCALE


def test_read_base_dbf_scales_thousand(tmp_path):
    """金额字段必须 x1000（千元->元），每股字段不乘。"""
    p = tmp_path / "base.dbf"
    fields = [
        ("SC", "C", 1, 0), ("GPDM", "C", 6, 0), ("GXRQ", "N", 8, 0),
        ("ZZC", "N", 14, 1), ("TZMGJZ", "N", 14, 3), ("ZGG", "N", 14, 2),
    ]
    _mk_dbf(p, fields, [["0", "000001", "20260815", "6028785.1",
                         "24.129", "1.24"]])
    rows = read_base_dbf(p)
    assert len(rows) == 1
    r = rows[0]
    assert r.code == "000001"
    assert r.total_assets == pytest.approx(6028785.1 * 1000)
    assert r.bps == pytest.approx(24.129)
    assert r.dt_eps == pytest.approx(1.24)


def test_read_base_dbf_skips_empty_code(tmp_path):
    p = tmp_path / "base.dbf"
    fields = [("SC", "C", 1, 0), ("GPDM", "C", 6, 0)]
    _mk_dbf(p, fields, [["0", ""], ["0", "000001"]])
    rows = read_base_dbf(p)
    assert len(rows) == 1
    assert rows[0].code == "000001"


def test_read_base_dbf_handles_blank_value(tmp_path):
    p = tmp_path / "base.dbf"
    fields = [("SC", "C", 1, 0), ("GPDM", "C", 6, 0), ("ZZC", "N", 14, 1)]
    _mk_dbf(p, fields, [["0", "000001", ""]])
    rows = read_base_dbf(p)
    assert rows[0].total_assets is None


# ── 真实文件 ────────────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 base.dbf")
def test_real_base_dbf_structure():
    t = read_dbf(HQ / "base.dbf")
    assert t.n_records > 8000
    assert len(t.fields) == 40
    names = [f.name for f in t.fields]
    for must in ("SC", "GPDM", "GXRQ", "ZZC", "JLY", "SHLY", "TZMGJZ"):
        assert must in names, f"缺字段 {must}"


@pytest.mark.skipif(not HAS_REAL, reason="本机无 base.dbf")
def test_real_base_dbf_anchor():
    """锚点：000001 平安银行总资产的量级（不是某一期的精确值）。

    [2026-10-28 修] 旧断言把「2026H1 ≈ 6.03 万亿」写死，而 `base.dbf` 是
    **随客户端更新的当期快照**：实测 2026-10-28 已滚到下一期（5.952 万亿，
    -1.26%），锚点随数据腐烂就把回归变成噪音。改为量级带 + 每股净资产宽松带，
    证明「单位换算没崩、也没串号」；精确数值比对交给带 `as_of` 的快照用例。
    """
    rows = read_base_dbf(HQ / "base.dbf")
    m = {r.code: r for r in rows}
    assert "000001" in m
    r = m["000001"]
    assert 1e12 <= r.total_assets <= 1e13, f"总资产越界: {r.total_assets!r}"
    assert r.bps == pytest.approx(24.1, abs=3.0), f"每股净资产异常: {r.bps!r}"
