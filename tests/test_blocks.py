"""test_blocks.py — 行业与板块解析。

覆盖四条踩坑经验（见 blocks.py docstring §二）：
  1. 计数两种编码（ASCII / u16）
  2. 名字可含 ASCII 字母数字
  3. 同一名字多计数候选取最大
  4. 400 上限标 truncated
"""
import struct
from pathlib import Path

import pytest

from tdxlocal_core.blocks import (
    HEADER, MAX_MEMBERS, Block, _count_candidates, _try_codes,
    read_all_blocks, read_blocks, read_industries,
)

HQ = Path(r"D:\ProgramFiles\tdx\T0002\hq_cache")
HAS_REAL = (HQ / "block_gn.dat").is_file() and (HQ / "tdxhy.cfg").is_file()


def _mk_block(name_gbk: bytes, codes, style="ascii"):
    """构造一条板块记录：名字 + \\x00 分隔 + 计数 + \\x00\\x02\\x00 + 7 字节代码。

    真实布局（block_zs.dat 实测）：
        中证A50 | 00 | 32 00 (u16=50) | 00 02 00 | 000333 00 000617 00 ...
    名字后必须有 0x00 分隔符，否则名字正则会把计数的数字吃掉。
    """
    n = len(codes)
    if style == "ascii":
        cnt = str(n).encode() + b"\x00"
    elif style == "u16":
        cnt = struct.pack("<H", n)
    else:
        cnt = struct.pack("<I", n)
    body = b"".join(c.encode() + b"\x00" for c in codes)
    return name_gbk + b"\x00" + cnt + b"\x00\x02\x00" + body + b"\x00" * 8


# ── 行业 ─────────────────────────────────────────────────────────
def test_read_industries(tmp_path):
    p = tmp_path / "tdxhy.cfg"
    p.write_bytes(
        "0|000001|T1001|||X500102\r\n"
        "1|600000|T110201|||X530101\r\n"
        "2|430017|T050105|||X2503\r\n".encode("gbk"))
    rows = read_industries(p)
    assert len(rows) == 3
    assert rows[0].market == "0" and rows[0].code == "000001"
    assert rows[0].tdx_industry == "T1001"
    assert rows[0].sw_industry == "X500102"
    assert rows[2].market == "2"


def test_read_industries_skips_bad_lines(tmp_path):
    p = tmp_path / "tdxhy.cfg"
    p.write_bytes("0|000001|T1001|||X500102\r\n坏行\r\n".encode("gbk"))
    assert len(read_industries(p)) == 1


# ── 板块：编码变体 ────────────────────────────────────────────────
@pytest.mark.parametrize("style", ["ascii", "u16", "u32"])
def test_block_count_encodings(tmp_path, style):
    """计数三种编码都要能解（实测见过 ascii 与 u16）。"""
    p = tmp_path / "block_gn.dat"
    blob = HEADER + b"\x00" * 35 + _mk_block("测试板块".encode("gbk"),
                                            ["000001", "600000"], style)
    p.write_bytes(blob)
    bl = read_blocks(p)
    assert len(bl) == 1
    assert bl[0].name == "测试板块"
    assert bl[0].codes == ["000001", "600000"]


def test_block_name_with_ascii(tmp_path):
    """名字含 ASCII 字母数字（如「中证A50」）不得被截断。"""
    p = tmp_path / "block_zs.dat"
    codes = [f"{600000 + i}" for i in range(50)]
    blob = HEADER + b"\x00" * 35 + _mk_block("中证A50".encode("gbk"), codes, "u16")
    p.write_bytes(blob)
    bl = read_blocks(p)
    assert len(bl) == 1
    assert bl[0].name == "中证A50", f"实际名={bl[0].name!r}"
    assert len(bl[0].codes) == 50


def test_block_prefers_max_count(tmp_path):
    """名字以数字结尾时，"50" 可能被当成计数的一部分 ⇒ 必须取能对上的最大值。"""
    p = tmp_path / "block_zs.dat"
    codes = [f"{600000 + i}" for i in range(50)]
    blob = HEADER + b"\x00" * 35 + _mk_block("上证50".encode("gbk"), codes, "u16")
    p.write_bytes(blob)
    bl = read_blocks(p)
    assert bl[0].name == "上证50"
    assert len(bl[0].codes) == 50, f"只解出 {len(bl[0].codes)} 只"


def test_truncated_flag():
    """成员数达上限 ⇒ truncated=True。"""
    assert Block(name="x", codes=["000001"] * MAX_MEMBERS).truncated
    assert not Block(name="x", codes=["000001"] * (MAX_MEMBERS - 1)).truncated


def test_bad_magic_raises(tmp_path):
    p = tmp_path / "block_gn.dat"
    p.write_bytes(b"NOT A REGISTRY FILE" + b"\x00" * 100)
    with pytest.raises(ValueError):
        read_blocks(p)


def test_helpers():
    b = b"abc88\x00" + b"0" * 20
    cands = _count_candidates(b, 3)
    assert any(c == 88 for c, _ in cands)
    assert _try_codes(b"000001\x00000002\x00", 0, 2) == ["000001", "000002"]
    assert _try_codes(b"000001\x00bad", 0, 2) is None


# ── 真实文件 ─────────────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无真实文件")
def test_real_industries():
    rows = read_industries(HQ / "tdxhy.cfg")
    assert len(rows) > 5000
    assert all(len(r.code) == 6 for r in rows)
    tdx = {r.tdx_industry for r in rows if r.tdx_industry}
    sw = {r.sw_industry for r in rows if r.sw_industry}
    assert len(tdx) > 80, f"通达信行业仅 {len(tdx)} 个"
    assert len(sw) > 200, f"申万行业仅 {len(sw)} 个"


@pytest.mark.skipif(not HAS_REAL, reason="本机无真实文件")
def test_real_blocks():
    d = read_all_blocks(HQ)
    assert set(d) == {"gn", "fg", "zs"}
    assert len(d["gn"]) > 250
    assert len(d["fg"]) > 140
    assert len(d["zs"]) > 100
    # 不得有重名（名字截断会导致重名）
    for key, blks in d.items():
        names = [b.name for b in blks]
        assert len(names) == len(set(names)), f"{key} 有重名"


@pytest.mark.skipif(not HAS_REAL, reason="本机无真实文件")
def test_real_block_index_fifty():
    """上证50/科创50 必须各 50 只（计数不截断的锚点）。"""
    d = read_all_blocks(HQ)
    by_name = {b.name: b for b in d["zs"]}
    for nm in ("上证50", "科创50", "深证50", "北证50"):
        if nm in by_name:
            assert len(by_name[nm].codes) == 50, f"{nm} 只解出 {len(by_name[nm].codes)} 只"
