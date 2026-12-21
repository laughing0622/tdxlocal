"""test_names.py — 证券主表 .tnf（代码 / 名称 / 拼音）。

四条踩坑经验对应四组测试（见 names.py docstring）：
  1. 两视图名称偏移不同（s=81 / m=73）
  2. 名称汉字之间可夹空格（五 粮 液）
  3. 名称可有 ASCII 前缀（TCL智家）
  4. 合并时按市场隔离（000993 沪指 vs 深股）
"""
from pathlib import Path

import pytest

from tdxlocal_core.names import (
    NAME_OFF_BY_VIEW, _read_name, _read_pinyin, read_all_names, read_tnf,
)

HQ = Path(r"D:\ProgramFiles\tdx\T0002\hq_cache")
HAS_REAL = (HQ / "shs.tnf").is_file()


def _rec(code: str, name_bytes: bytes, pinyin: bytes = b"", size: int = 360) -> bytes:
    b = bytearray(size)
    b[19:19 + len(pinyin)] = pinyin
    b[50:56] = code.encode()
    off = 81 if size == 360 else 73
    b[off:off + len(name_bytes)] = name_bytes
    return bytes(b)


# ── 名称读取 ────────────────────────────────────────────────────
def test_read_name_plain():
    seg = bytearray(360)
    gbk = "浦发银行".encode("gbk")
    seg[81:81 + len(gbk)] = gbk
    assert _read_name(bytes(seg), "s") == "浦发银行"


def test_read_name_with_spaces():
    """汉字之间夹空格（五 粮 液）不得被切断。"""
    seg = bytearray(360)
    gbk = "五 粮 液".encode("gbk")
    seg[81:81 + len(gbk)] = gbk
    assert _read_name(bytes(seg), "s") == "五粮液"


def test_read_name_ascii_prefix():
    """ASCII 前缀（TCL智家）不得丢掉 ASCII 部分。"""
    seg = bytearray(360)
    raw = "TCL智家".encode("gbk")
    seg[81:81 + len(raw)] = raw
    assert _read_name(bytes(seg), "s") == "TCL智家"


def test_read_name_star_st():
    seg = bytearray(360)
    raw = "*ST青松".encode("gbk")
    seg[81:81 + len(raw)] = raw
    out = _read_name(bytes(seg), "s")
    assert "青松" in out and "ST" in out


def test_read_name_empty():
    assert _read_name(bytes(360), "s") == ""


def test_read_name_m_view_offset():
    """m 视图名称在 73（不是 81）。"""
    seg = bytearray(314)
    gbk = "宁德时代".encode("gbk")
    seg[73:73 + len(gbk)] = gbk
    assert _read_name(bytes(seg), "m") == "宁德时代"


def test_read_pinyin():
    seg = bytearray(360)
    seg[19:19 + 6] = b"KCZZET"
    assert _read_pinyin(bytes(seg)) == "KCZZET"


def test_read_pinyin_rejects_non_ascii():
    seg = bytearray(360)
    seg[19:25] = b"\xff\xfe\xfd\xfc\xfb\xfa"
    assert _read_pinyin(bytes(seg)) == ""


# ── 文件解析 ────────────────────────────────────────────────────
def test_read_tnf(tmp_path):
    p = tmp_path / "shs.tnf"
    rec = _rec("600000", "浦发银行".encode("gbk"), b"PFYH")
    p.write_bytes(rec + _rec("600519", "贵州茅台".encode("gbk"), b"GZMT"))
    rows = read_tnf(p)
    assert len(rows) == 2
    assert rows[0].code == "600000"
    assert rows[0].name == "浦发银行"
    assert rows[0].pinyin == "PFYH"
    assert rows[0].market == "sh"
    assert rows[0].view == "s"


def test_read_tnf_skips_bad_code(tmp_path):
    p = tmp_path / "shs.tnf"
    bad = bytearray(360)
    bad[50:56] = b"ABCDEF"
    p.write_bytes(bytes(bad) + _rec("600000", "浦发银行".encode("gbk")))
    assert len(read_tnf(p)) == 1


def test_read_all_names_prefers_correct_market(tmp_path):
    """同一 code 在两市场都有（000993 沪指 vs 深股）⇒ 必须按代码段选对市场。"""
    (tmp_path / "shs.tnf").write_bytes(_rec("000993", "全指信息".encode("gbk")))
    (tmp_path / "szs.tnf").write_bytes(_rec("000993", "闽东电力".encode("gbk")))
    m = read_all_names(tmp_path)
    assert m["000993"].name == "闽东电力", f"实际={m['000993'].name!r}"
    assert m["000993"].market == "sz"


def test_read_all_names_six_digit_prefers_sh(tmp_path):
    (tmp_path / "shs.tnf").write_bytes(_rec("600000", "浦发银行".encode("gbk")))
    (tmp_path / "szs.tnf").write_bytes(_rec("600000", "错误的深市名".encode("gbk")))
    m = read_all_names(tmp_path)
    assert m["600000"].market == "sh"


# ── 真实文件 ────────────────────────────────────────────────────
@pytest.mark.skipif(not HAS_REAL, reason="本机无 .tnf")
def test_real_anchor_names():
    m = read_all_names(HQ)
    anchors = {
        "600000": "浦发银行", "600519": "贵州茅台",
        "601318": "中国平安", "300750": "宁德时代",
        "000858": "五粮液",
    }
    for code, want in anchors.items():
        assert code in m, f"缺 {code}"
        assert m[code].name == want, f"{code}: {m[code].name!r} != {want!r}"


@pytest.mark.skipif(not HAS_REAL, reason="本机无 .tnf")
def test_real_coverage():
    m = read_all_names(HQ)
    assert len(m) > 50000
    with_name = sum(1 for v in m.values() if v.name)
    assert with_name / len(m) > 0.9, f"名称覆盖率仅 {with_name / len(m):.1%}"
