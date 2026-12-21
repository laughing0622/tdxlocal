"""test_funds.py — 基金板块 jjblock.dat。"""
from pathlib import Path

import pytest

from tdxlocal_core.funds import FundBlock, read_jjblock

HQ = Path(r"D:\ProgramFiles\tdx\T0002\hq_cache")
HAS_REAL = (HQ / "jjblock.dat").is_file()


def test_parse_basic(tmp_path):
    p = tmp_path / "jjblock.dat"
    p.write_bytes(
        "#沪深300增强基金\r\n33,000176\r\n33,000311\r\n"
        "#中证500增强基金\r\n33,000478\r\n".encode("gbk"))
    r = read_jjblock(p)
    assert len(r) == 2
    assert r[0].name == "沪深300增强基金"
    assert r[0].codes == ["000176", "000311"]
    assert r[1].name == "中证500增强基金"
    assert r[1].codes == ["000478"]


def test_skip_malformed_lines(tmp_path):
    p = tmp_path / "jjblock.dat"
    p.write_bytes(
        "#A\r\n33,000176\r\n乱行\r\n33,abc\r\n33,000311\r\n".encode("gbk"))
    r = read_jjblock(p)
    assert len(r) == 1
    assert r[0].codes == ["000176", "000311"]


def test_empty_file(tmp_path):
    p = tmp_path / "jjblock.dat"
    p.write_bytes(b"")
    assert read_jjblock(p) == []


def test_codes_before_any_name_ignored(tmp_path):
    p = tmp_path / "jjblock.dat"
    p.write_bytes("33,000176\r\n#A\r\n33,000311\r\n".encode("gbk"))
    r = read_jjblock(p)
    assert len(r) == 1
    assert r[0].codes == ["000311"]


def test_fundblock_dataclass():
    b = FundBlock(name="x", codes=["000001"])
    assert b.name == "x" and b.codes == ["000001"]


@pytest.mark.skipif(not HAS_REAL, reason="本机无 jjblock.dat")
def test_real_jjblock():
    r = read_jjblock(HQ / "jjblock.dat")
    assert len(r) >= 30, f"仅 {len(r)} 个板块"
    total = sum(len(b.codes) for b in r)
    assert total > 4000, f"仅 {total} 个成员"
    assert all(b.codes for b in r)
    names = [b.name for b in r]
    assert len(names) == len(set(names)), "板块重名"
