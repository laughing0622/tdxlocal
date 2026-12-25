# -*- coding: utf-8 -*-
"""test_golden_fixtures.py — 无通达信环境也能跑的黄金样本回归。

对照 `tests/fixtures/expectations.json`（由 `make_fixtures.py` 生成的
**纯合成字节**）。这组用例不依赖 `D:\\ProgramFiles\\tdx`，因此 CI / 评审者 /
下游使用者都能复现——补上 `tests/` 里 66 处 `skipif(not HAS_REAL)` 留下的
可复现性缺口。

锁定四件事：
1. 字节未被悄悄改动（sha256）
2. 三档价格倍率（股票 ÷100 / ETF ÷1000 / 转债 ÷10000）
3. 成交量单位逐行切换（F-001）能被识别，不靠固定系数
4. 损坏输入必须报错，不静默丢数据
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from tdxlocal import units, volume
from tdxlocal.api import TDXClient

# 公开仓（GitHub）只含 SDK 源码，CORE 实现不随仓分发：本文件里要动 CORE 的用例
# （二进制解析、分钟线、严格模式）在无 core 环境整体 skip；字节 sha256 锁定与
# 价格倍率映射只依赖 SDK，照样跑。
try:
    from tdxlocal_core import binary
    _HAS_CORE = True
except Exception:                                # noqa: BLE001
    binary = None                                # type: ignore[assignment]
    _HAS_CORE = False

needs_core = pytest.mark.skipif(
    not _HAS_CORE, reason="公开仓仅含 SDK：CORE 实现随 wheel 分发，装 wheel 后此组转绿")

FIX = Path(__file__).resolve().parent / "fixtures"
MINI = FIX / "mini_vipdoc"
EXP = json.loads((FIX / "expectations.json").read_text(encoding="utf-8"))


def _day_path(code: str, market: str) -> Path:
    return MINI / "vipdoc" / market / "lday" / f"{market}{code}.day"


def _approx(x):
    return pytest.approx(x, rel=1e-6)


# ── 1. 字节锁定 ──────────────────────────────────────────────────
@pytest.mark.parametrize("rel,expected", sorted(EXP["sha256"].items()))
def test_fixture_bytes_unchanged(rel, expected):
    """fixture 被改动时必须红——否则黄金样本失去意义。"""
    blob = (FIX / rel).read_bytes()
    assert hashlib.sha256(blob).hexdigest() == expected
    assert len(blob) % 32 in (0, 3), "样本只允许整记录或 3 字节残尾"


# ── 2. 三档价格倍率 + 成交量换算 ────────────────────────────────
@needs_core
@pytest.mark.parametrize("code,market", [
    ("600000", "sh"), ("113066", "sh"), ("510300", "sh"), ("430047", "bj"),
])
def test_convert_day_matches_expectations(code, market):
    ac = units.classify(code, market)
    case_key = f"{market}{code}"
    case = EXP["expectations"][case_key]

    assert ac.value == case["asset_class"]
    assert units.price_divisor(ac) == case["price_divisor"]
    assert units.volume_scale(ac) == case["volume_scale"]

    raws = binary.read_day_file(_day_path(code, market))
    assert len(raws) == len(case["records"])
    for raw, exp in zip(raws, case["records"]):
        conv = units.convert_day(raw, ac)
        assert conv.date == exp["date"]
        assert conv.open == _approx(exp["open"])
        assert conv.high == _approx(exp["high"])
        assert conv.low == _approx(exp["low"])
        assert conv.close == _approx(exp["close"])
        assert conv.amount == _approx(exp["amount"])
        assert conv.volume == exp["volume"]


@needs_core
def test_cb_volume_hand_to_piece():
    """转债原始单位是「手」，本项目输出「张」= 原始 ×10（不是 ×1、不是 ×0.01）。"""
    raws = binary.read_day_file(_day_path("113066", "sh"))
    conv = units.convert_day(raws[0], units.AssetClass.CB)
    assert raws[0].volume == 1_000          # 原始：手
    assert conv.volume == 10_000            # 换算：张


# ── 3. 逐行成交量单位切换（F-001）────────────────────────────────
@needs_core
def test_implied_volume_immune_to_unit_switch():
    """同一个文件内「股 ↔ 手」切换：amount/price 反解必须逐行正确。"""
    case = EXP["expectations"]["sh600000"]
    raws = binary.read_day_file(_day_path("600000", "sh"))
    div = units.price_divisor(units.AssetClass.STOCK)

    got = []
    for raw in raws:
        iv = volume.implied_volume(raw.close, raw.amount, raw.volume, div)
        assert iv.method == "amount_implied"
        got.append([raw.date, round(iv.unit_factor, 2)])
    assert got == case["implied_unit_factors"]
    # 该文件第 2 行的隐含倍数 = 100（手），若用固定系数必然算错 100 倍
    assert dict((d, f) for d, f in got)[20260106] == 100.0


@needs_core
def test_detect_unit_switch_reports_all_amount_implied_rows():
    raws = binary.read_day_file(_day_path("600000", "sh"))
    div = units.price_divisor(units.AssetClass.STOCK)
    switches = volume.detect_unit_switch(raws, div)
    factors = dict(switches)
    assert factors[20260106] == 100.0
    assert factors[20260105] == 1.0 and factors[20260107] == 1.0


# ── 4. 分钟线：压缩日期 + 价格已是元 ────────────────────────────
@needs_core
def test_minute_compressed_date_and_real_price():
    case = EXP["expectations"]["minute_sh600000"]
    p = MINI / "vipdoc" / "sh" / "minline" / "sh600000.lc1"
    raws = binary.read_min_file(p)
    assert len(raws) == len(case["decode"])

    y, mo, d = binary.decode_minute_date(raws[0].date_raw)
    assert [y, mo, d] == case["decode"][0]
    assert [list(binary.decode_minute_time(r.minute_raw)) for r in raws] == case["times"]
    # 分钟线价格不乘/除任何倍率
    assert float(raws[0].close) == _approx(10.02)


# ── 5. 损坏输入必须报错 ──────────────────────────────────────────
@needs_core
def test_corrupt_tail_strict_raises_and_lax_truncates():
    case = EXP["expectations"]["corrupt_sh600001_tail3"]
    bad = FIX / "corrupt" / "sh600001_tail3.day"
    assert bad.stat().st_size == case["complete_records"] * 32 + case["tail_bytes"]

    assert len(binary.read_day_file(bad)) == case["complete_records"]   # 默认可容错
    with pytest.raises(binary.TdxFormatError):
        binary.read_day_file(bad, strict=True)                         # 严格模式必须红


# ── 6. 端到端：目录结构 → bars（不碰真实 vipdoc）─────────────────
@needs_core
def test_end_to_end_daily_bars_from_fixture_vipdoc():
    client = TDXClient(install=MINI)
    bars = client.bars("600000.SH", count=10)
    assert [b["date"] for b in bars] == ["20260105", "20260106", "20260107"]
    assert bars[-1]["close"] == _approx(10.6)
    assert bars[-1]["volume"] == 15_000_000
    # 显式 market 与 ts_code 后缀等价
    assert client.bars("600000", market="sh", count=10) == bars
    # 缺失标的返回空列表，不抛异常（库的对外契约）
    assert client.bars("999999.SH", count=1) == []


@needs_core
def test_end_to_end_minute_bars_from_fixture_vipdoc():
    client = TDXClient(install=MINI)
    bars = client.bars("600000.SH", period="1m", count=10)
    assert [b["date"] for b in bars] == ["20260105", "20260105"]
    assert bars[0]["time"] == 570 and bars[0]["close"] == _approx(10.02)
