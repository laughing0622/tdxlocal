# -*- coding: utf-8 -*-
"""make_fixtures.py — 生成确定性的迷你 vipdoc 黄金样本。

## 为什么需要这个

`tests/` 里 66 处 `skipif(not HAS_REAL)` 的端到端用例，只在"本机装了通达信
且 vipdoc 落在 D:\\ProgramFiles\\tdx"时才真的执行。换一台机器（CI、评审者、
下游使用者）= 这批用例集体消失，等于没有回归保护。

本脚本产出**纯合成字节**（不含任何通达信行情，无版权问题），入库后任何人
clone 即可跑 `tests/test_golden_fixtures.py`。

## 纪律

- **不复用 `tdxlocal.binary` 的 struct 常量**：格式定义在这里独立写死，
  否则解析器改错时 fixture 会跟着错，测试变成自我印证。
- 重跑本脚本必须产出逐字节相同的文件（sha256 记在 `expectations.json`）。
- 数据是编的，不是真实行情：价格/量都是整数化后的假值。

用法::

    python tests/fixtures/make_fixtures.py
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
MINI = HERE / "mini_vipdoc"
CORRUPT = HERE / "corrupt"

# 与 docs 中的格式定义一致，但**在此独立声明**（见上方纪律）
DAY_FMT = "<IIIIIfII"      # date open high low close amount volume rsv
MIN_FMT = "<HHfffffII"     # date_raw minute_raw open high low close amount volume rsv

# ── 合成数据（单位：原始整数/f32，未换算）──────────────────────────
# 股票 600000：故意让第 2 行成交量用「手」，用于验证逐行单位切换检测（F-001）
STOCK_ROWS = [
    # date,      open, high, low, close, amount(元),      volume(原始), rsv
    (20260105, 1000, 1050, 990, 1020, 102_000_000.0, 10_000_000, 0),
    (20260106, 1020, 1060, 1010, 1050, 105_000_000.0,    100_000, 0),
    (20260107, 1050, 1070, 1040, 1060, 159_000_000.0, 15_000_000, 0),
]

# 可转债 113066：价格 ×10000（元/张），成交量原始单位=手（1 手 = 10 张）
CB_ROWS = [
    (20260105, 1_200_000, 1_210_000, 1_195_000, 1_205_000, 1_205_000.0, 1_000, 0),
    (20260106, 1_205_000, 1_215_000, 1_200_000, 1_210_000, 605_000.0, 500, 0),
]

# ETF 510300：价格 ×1000
ETF_ROWS = [
    (20260105, 4000, 4050, 3990, 4020, 4_020_000.0, 1_000_000, 0),
]

# 北交所 430047：股票口径 ×100
BJ_ROWS = [
    (20260105, 2000, 2020, 1980, 2010, 2_010_000.0, 1_000_000, 0),
]

# 沪指 000001：指数口径 ×100，量额可信（÷1000 千元）
# reserved = 市场宽度：低 16 位=上涨家数、高 16 位=下跌家数
# （实测 sh000001 20261027 → 0x07f50123：291 涨 / 2037 跌）
INDEX_SH_ROWS = [
    (20260105, 360000, 365000, 359000, 364000, 452_000_000_000.0, 320_000_000,
     0x04CC042E),                                   # 1070 涨 / 1228 跌
    (20260106, 364000, 366000, 362000, 365000, 410_000_000_000.0, 300_000_000,
     0x01B5073D),                                   # 1853 涨 / 437 跌
    (20260107, 365000, 368000, 363000, 367000, 398_000_000_000.0, 290_000_000,
     0x07F50123),                                   # 291 涨 / 2037 跌
]

# 深成指 399001：指数量额口径与成分股统计相关（非固定倍率）⇒ 接口必须返回 None
INDEX_SZ_ROWS = [
    (20260105, 1100000, 1115000, 1095000, 1110000, 51_000_000_000.0, 28_000_000, 0),
]

# 成交量溢出样本（I-14）：volRaw 超过 u32 语义上限时，reserved 高 24 位
# 置 0xC36400、低 8 位存余数 ⇒ real = volRaw×100 + (rsv & 0xFF)。
# 真实案例：sh510050 20150629（volRaw=77,379,370、余数 85、amount/price 差 100.8×）。
OVERFLOW_RSV = 0xC3640000 + 85
OVERFLOW_ROWS = [
    (20260105, 2660, 2680, 2650, 2660, 20_740_000_000.0, 77_379_370, OVERFLOW_RSV),
]


def _minute_date_raw(year: int, month: int, day: int) -> int:
    """日线 YYYYMMDD → 分钟线压缩 u16（year-2004)*2048 + month*100 + day。"""
    return (year - 2004) * 2048 + month * 100 + day


MIN_ROWS = [
    # date_raw, minute_raw, open, high, low, close, amount, volume, rsv
    (_minute_date_raw(2026, 1, 5), 570, 10.00, 10.05, 9.98, 10.02, 1_000_000.0, 100_000, 0),
    (_minute_date_raw(2026, 1, 5), 571, 10.02, 10.06, 10.00, 10.04, 900_000.0, 90_000, 0),
]


def _write(path: Path, fmt: str, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = b"".join(struct.pack(fmt, *r) for r in rows)
    path.write_bytes(blob)


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> dict:
    targets = {
        MINI / "vipdoc/sh/lday/sh600000.day": (DAY_FMT, STOCK_ROWS),
        MINI / "vipdoc/sh/lday/sh113066.day": (DAY_FMT, CB_ROWS),
        MINI / "vipdoc/sh/lday/sh510300.day": (DAY_FMT, ETF_ROWS),
        MINI / "vipdoc/bj/lday/bj430047.day": (DAY_FMT, BJ_ROWS),
        MINI / "vipdoc/sh/lday/sh000001.day": (DAY_FMT, INDEX_SH_ROWS),
        MINI / "vipdoc/sz/lday/sz399001.day": (DAY_FMT, INDEX_SZ_ROWS),
        MINI / "vipdoc/sh/lday/sh510050.day": (DAY_FMT, OVERFLOW_ROWS),
        MINI / "vipdoc/sh/minline/sh600000.lc1": (MIN_FMT, MIN_ROWS),
    }
    for path, (fmt, rows) in targets.items():
        _write(path, fmt, rows)

    # 坏样本：1 条完整记录 + 3 字节残尾（非 32 整数倍）
    bad = CORRUPT / "sh600001_tail3.day"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_bytes(struct.pack(DAY_FMT, *STOCK_ROWS[0]) + b"\x01\x02\x03")

    all_files = list(targets) + [bad]
    manifest = {
        "_note": "纯合成字节，不含真实行情；由 tests/fixtures/make_fixtures.py 生成",
        "generator": "tests/fixtures/make_fixtures.py",
        "raw_formats": {"day": DAY_FMT, "min": MIN_FMT},
        "sha256": {p.relative_to(HERE).as_posix(): sha256_of(p) for p in all_files},
    }
    return manifest


# ── 期望值（换算后，供测试对照）──────────────────────────────────
EXPECTATIONS = {
    "sh600000": {
        "market": "sh", "asset_class": "stock",
        "price_divisor": 100, "volume_scale": 1,
        "records": [
            {"date": 20260105, "open": 10.0, "high": 10.5, "low": 9.9, "close": 10.2,
             "amount": 102_000_000.0, "volume": 10_000_000, "implied_unit_factor": 1.0},
            {"date": 20260106, "open": 10.2, "high": 10.6, "low": 10.1, "close": 10.5,
             "amount": 105_000_000.0, "volume": 100_000, "implied_unit_factor": 100.0},
            {"date": 20260107, "open": 10.5, "high": 10.7, "low": 10.4, "close": 10.6,
             "amount": 159_000_000.0, "volume": 15_000_000, "implied_unit_factor": 1.0},
        ],
        "implied_unit_factors": [[20260105, 1.0], [20260106, 100.0], [20260107, 1.0]],
    },
    "sh113066": {
        "market": "sh", "asset_class": "cb",
        "price_divisor": 10000, "volume_scale": 10,
        "records": [
            {"date": 20260105, "open": 120.0, "high": 121.0, "low": 119.5, "close": 120.5,
             "amount": 1_205_000.0, "volume": 10_000, "implied_unit_factor": 10.0},
            {"date": 20260106, "open": 120.5, "high": 121.5, "low": 120.0, "close": 121.0,
             "amount": 605_000.0, "volume": 5_000, "implied_unit_factor": 10.0},
        ],
        "implied_unit_factors": [],
    },
    "sh510300": {
        "market": "sh", "asset_class": "etf",
        "price_divisor": 1000, "volume_scale": 1,
        "records": [
            {"date": 20260105, "open": 4.0, "high": 4.05, "low": 3.99, "close": 4.02,
             "amount": 4_020_000.0, "volume": 1_000_000, "implied_unit_factor": 1.0},
        ],
        "implied_unit_factors": [],
    },
    "bj430047": {
        "market": "bj", "asset_class": "stock",
        "price_divisor": 100, "volume_scale": 1,
        "records": [
            {"date": 20260105, "open": 20.0, "high": 20.2, "low": 19.8, "close": 20.1,
             "amount": 2_010_000.0, "volume": 1_000_000, "implied_unit_factor": 1.0},
        ],
        "implied_unit_factors": [],
    },
    "minute_sh600000": {
        "decode": [[2026, 1, 5], [2026, 1, 5]],
        "times": [[9, 30], [9, 31]],
        "prices_are_real": True,
    },
    "corrupt_sh600001_tail3": {
        "complete_records": 1, "tail_bytes": 3,
        "strict_raises": "TdxFormatError",
    },
    "sh000001": {
        "market": "sh", "asset_class": "index",
        "price_divisor": 100, "volume_scale": None,
        "trade_dates": [20260105, 20260106, 20260107],
        "close": [3640.0, 3650.0, 3670.0],
        "amount_is_trusted": True,
    },
    "sz399001": {
        "market": "sz", "asset_class": "index",
        "price_divisor": 100, "volume_scale": None,
        "trade_dates": [20260105],
        "close": [11100.0],
        "amount_is_trusted": False,
    },
    "sh510050_overflow": {
        "market": "sh", "asset_class": "etf",
        "price_divisor": 1000, "volume_scale": 1,
        "raw_volume": 77_379_370,
        "reserved_low_byte": 85,
        "restored_volume": 7_737_937_085,
        "note": "不还原会低估 100 倍（I-14）",
    },
}


def main() -> None:
    manifest = build()
    manifest["expectations"] = EXPECTATIONS
    out = HERE / "expectations.json"
    out.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    rel = [p for p in manifest["sha256"]]
    print(f"wrote {out}  ({len(rel)} fixture files)")
    for k, v in manifest["sha256"].items():
        print(f"  {v[:16]}  {k}")


if __name__ == "__main__":
    main()
