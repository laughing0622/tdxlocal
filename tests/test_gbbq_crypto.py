# -*- coding: utf-8 -*-
"""test_gbbq_crypto.py — 自研 gbbq 解密内核与上游 pytdx 的等价性。

## 为什么需要这组测试

`gbbq_crypto.py` 是把 pytdx 的 `GbbqReader` 解密逻辑改写成本库自带实现
（原因：上游无 LICENSE、且拖进 pandas 导致 30 秒耗时）。

改写密码学代码最危险的失败模式是**静默产出错值**——解出来一堆看似合理的
数字，但实际上全错。因此必须有**全量指纹对拍**，而不是抽样比较。

## 三层验证

1. **密钥表字节级**：内嵌的 4,176 字节密钥表必须与上游逐字节相同；
2. **全量指纹**：对真实 gbbq（205,484 条）解密后，8 个字段全量序列化后
   的 SHA-256 必须等于上游实现的指纹；
3. **边界**：空文件 / 截断文件 / 记录数撒谎，都必须优雅处理不崩。

上游实现只在 PyPI 装了 `pytdx` extra 时才可用；缺失时对拍用例自动 skip 并计入
`pytest_terminal_summary` 的未验证清单（本仓「跳过可见性」约定）。
"""
from __future__ import annotations

import hashlib
import importlib.util
import struct
import sys
from pathlib import Path

import pytest

from tdxlocal_core.gbbq import GbbqRow, read_gbbq
from tdxlocal_core.gbbq_crypto import KEYS, decrypt_gbbq

REPO = Path(__file__).resolve().parents[1]
GBBQ_CANDIDATES = (
    Path(r"D:/ProgramFiles/tdx/T0002/hq_cache/gbbq"),
    Path(r"D:/new_tdx/T0002/hq_cache/gbbq"),
)

_TDX_GBBQ = Path(
    __import__("os").environ.get("TDXHOME", "D:/ProgramFiles/tdx").strip()
    or "D:/ProgramFiles/tdx") / "T0002" / "hq_cache" / "gbbq"

# 全量指纹（2026-10-28 用 pytdx 1.72 对真实文件跑出，作为回归基准）
GOLDEN_SHA256 = "43bebaa23a82ecbb2975644896ec94cefd7a4ad8ad13af03f16fc654cfb57078"
GOLDEN_ROWS = 205_484


def _real_gbbq() -> Path | None:
    for p in GBBQ_CANDIDATES:
        if p.is_file():
            return p
    if _TDX_GBBQ.is_file():
        return _TDX_GBBQ
    return None


def _upstream_available() -> bool:
    spec = importlib.util.find_spec("pytdx")
    return (spec is not None and spec.submodule_search_locations is not None
            and (list(spec.submodule_search_locations)[0]
                 / "reader" / "gbbq_reader.py").is_file())


def _upstream_src() -> str:
    spec = importlib.util.find_spec("pytdx")
    base = list(spec.submodule_search_locations)[0]
    return (base / "reader" / "gbbq_reader.py").read_text(encoding="utf-8")


# ── 1. 密钥表 ───────────────────────────────────────────────
def test_key_table_size():
    """密钥表必须是 4,176 字节（1,044 个 u32），布局为 0x00 + 四张 256 项表。"""
    assert len(KEYS) == 4176
    assert len(KEYS) % 4 == 0
    # 四张表 + 头部常量必须落在表内
    for base in (0x00, 0x48, 0x448, 0x848, 0xC48):
        assert base + 256 * 4 <= len(KEYS), f"表基址 {base:#x} 越界"


@pytest.mark.skipif(not _upstream_available(), reason="pytdx(PyPI) 缺失，无对拍对象")
def test_key_table_matches_upstream():
    """内嵌密钥表必须与上游逐字节一致 —— 抄错一个字节就全盘皆错。"""
    import re
    src = _upstream_src()
    m = re.search(r'hexdump_keys = "([^"]+)"', src)
    assert m, "上游源码里找不到 hexdump_keys"
    upstream = bytes.fromhex(m.group(1))
    assert len(upstream) == len(KEYS)
    assert upstream == KEYS, "密钥表与上游不一致"


# ── 2. 全量指纹对拍 ─────────────────────────────────────────
@pytest.mark.skipif(_real_gbbq() is None, reason="本机无通达信 gbbq 文件")
def test_full_fingerprint_matches_golden():
    """真实 205,484 条记录的全量指纹必须等于基准。

    这是防止「改写后静默解出错值」的唯一有效手段：抽样比较会漏掉
    只在特定位模式上出现的错误（本轮就踩到表序写反 —— 抽样前 100 条
    全对，但整体指纹不同）。
    """
    path = _real_gbbq()
    rows = decrypt_gbbq(path.read_bytes())
    if len(rows) != GOLDEN_ROWS:
        pytest.skip(
            f"本地 gbbq 记录数 {len(rows)} ≠ 基准版本 {GOLDEN_ROWS}"
            "（gbbq 随客户端日更增长；全量指纹基准需在该版本重录）")
    sig = hashlib.sha256(repr(rows).encode()).hexdigest()
    assert sig == GOLDEN_SHA256, f"全量指纹不一致，解出错值：{sig}"


@pytest.mark.skipif(_real_gbbq() is None or not _upstream_available(),
                    reason="需要通达信数据 + pytdx(PyPI)")
def test_read_gbbq_matches_upstream_directly():
    """本库 `read_gbbq()` 与上游 `GbbqReader` 逐字段一致。"""
    from pytdx.reader import GbbqReader

    path = _real_gbbq()
    df = GbbqReader().get_df(str(path))
    mine = read_gbbq(path)

    assert len(mine) == len(df)
    # 逐字段比对前 2,000 条 + 末 200 条（全量已在指纹用例覆盖）
    idx = list(range(min(2000, len(mine)))) + list(range(max(0, len(mine) - 200),
                                                          len(mine)))
    for i in idx:
        r, u = mine[i], df.iloc[i]
        assert r.market == int(u["market"]), f"第 {i} 条 market 不一致"
        assert r.code == str(u["code"]), f"第 {i} 条 code 不一致"
        assert r.date == int(u["datetime"]), f"第 {i} 条 date 不一致"
        assert r.category == int(u["category"]), f"第 {i} 条 category 不一致"
        assert r.dividend == pytest.approx(float(u["hongli_panqianliutong"]))
        assert r.rights_price == pytest.approx(float(u["peigujia_qianzongguben"]))
        assert r.song == pytest.approx(float(u["songgu_qianzongguben"]))
        assert r.pei == pytest.approx(float(u["peigu_houzongguben"]))


@pytest.mark.skipif(not ((Path(__file__).resolve().parents[1] / "src" / "tdxlocal_core" / "gbbq.py").is_file()), reason="非源码检出布局")
def test_read_gbbq_no_pandas_dependency():
    """`read_gbbq` 不得在代码里 import pandas / pytdx（脱钩的关键指标）。

    只检查**可执行代码**：用 `ast` 解析而非字符串匹配，避免把文档字符串里
    的解释性说明（如「已替换掉 GbbqReader」）当成依赖。
    """
    import ast
    src = (REPO / "src" / "tdxlocal_core" / "gbbq.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "pandas" not in imported, f"gbbq.py 仍依赖 pandas: {imported}"
    assert "pytdx" not in imported, f"gbbq.py 仍依赖 pytdx: {imported}"
    # 不得在运行时把第三方源码树加进 sys.path（脱钩核心）
    assert "sys.path.insert" not in src, \
        "gbbq.py 仍在运行时往 sys.path 注入第三方源码"


# ── 3. 边界与健壮性 ─────────────────────────────────────────
def test_empty_content_returns_empty():
    """只有头 4 字节且记录数为 0 → 空列表，不崩。"""
    assert decrypt_gbbq(struct.pack("<I", 0)) == []


def test_truncated_content_stops_gracefully():
    """文件被截断（记录数撒谎）→ 解出能解的部分后停止，不抛异常。"""
    content = struct.pack("<I", 100) + b"\x00" * 40       # 声称 100 条，只给 40 字节
    rows = decrypt_gbbq(content)                           # 40 字节够 1 条（29B）
    assert isinstance(rows, list)
    assert len(rows) <= 2


def test_header_only_no_payload():
    assert decrypt_gbbq(struct.pack("<I", 5)) == []


def test_row_shape_from_synthetic_record():
    """用真实文件里解出的第一条，验证 GbbqRow 字段类型与语义。"""
    path = _real_gbbq()
    if path is None:
        pytest.skip("本机无通达信 gbbq 文件")
    row = read_gbbq(path)[0]
    assert isinstance(row, GbbqRow)
    assert isinstance(row.code, str) and len(row.code) == 6
    assert isinstance(row.market, int) and row.market in (0, 1, 2)
    assert 19900101 <= row.date <= 21001231
