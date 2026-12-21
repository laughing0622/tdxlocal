"""units.py — 价格倍率与成交量单位（本项目最容易错、错了不报错的地方）。

## 为什么单独成模块

现存三个解析库（pytdx / tdxpy / mootdx）的系数表实测**有错**：
`SZ_BOND` 给 `volume × 0.01`，而 `SH_BOND` 给 `× 1.0` —— 同一资产类别沪深两套口径，
且 `× 0.01` 既不是「张」也不是「手」。详见 docs/RESOURCES.md §2.3。

本项目不复用它们的系数，自己按实测锚定一份，并由 Q1 单位自洽检查持续验证。

## 实测锚定方法

对当日有成交的每一行，用恒等式反解：

    unit_price = amount / volume            # 元 / (股|份|手)
    ratio      = raw_close / unit_price     # 即应使用的价格倍率

2026-10-21 对 9,725 只有成交标的扫描结果：

    股票   5,288 只 → 5,246 只 ×100   （其余为 B 股/指数，见下）
    ETF    1,683 只 → 1,679 只 ×1000
    转债     308 只 →   308 只 ×10000（100%）

⇒ 价格倍率**按类别分三档**，绝不可用单一常数。

## 成交量单位

| 类别 | 原始 raw_vol 单位 | 本项目输出单位 | 换算 |
|---|---|---|---|
| 股票 | 股 | 股 | ×1 |
| ETF/LOF | 份 | 份 | ×1 |
| **可转债** | **手（=10 张）** | **张** | **×10** |
| 指数 | 股(成交股数) | 不采信 | — |
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class AssetClass(str, Enum):
    STOCK = "stock"
    ETF = "etf"
    CB = "cb"
    INDEX = "index"
    UNKNOWN = "unknown"


class UnitError(ValueError):
    """代码段无法归类，或单位换算遇到不可信类别。"""


# ── 代码段 → 资产类别 ──────────────────────────────────────────────
# ⚠️ 本库自持此表以便独立运行；前缀错分曾导致按错市场取数、静默无数据
#    的病型，逐段实测定案。

_CB_PREFIX2 = ("11", "12")
_ETF_PREFIX3 = (
    "510", "511", "512", "513", "515", "516", "517", "518",
    "560", "561", "562", "563", "588", "589",
    "159", "501", "502", "506", "508",
)
_INDEX_PREFIX3 = (
    "000",   # 沪指 000001 等（注意与深市 000001 冲突，靠市场消歧）
    "399",   # 深证成指系列
    "880", "881", "882", "883", "884", "885", "886", "887", "888", "889",
)
_STOCK_PREFIX2 = ("60", "68", "00", "30", "90", "20")


def classify(code: str, market: str | None = None) -> AssetClass:
    """6 位代码 → 资产类别。

    market ∈ {"sh","sz","bj", None}，用于消歧（如 000001 沪指 vs 平安银行）。
    无法归类 ⇒ 抛 UnitError（**不静默按股票处理**，见 REQUIREMENTS R2.5）。
    """
    code = str(code).strip()
    if len(code) != 6 or not code.isdigit():
        raise UnitError(f"非法代码: {code!r}")

    p2, p3 = code[:2], code[:3]
    mk = (market or "").lower()

    # 可转债：沪 11xxxx、深 12xxxx
    if p2 in _CB_PREFIX2:
        return AssetClass.CB

    # 指数：必须在股票判定之前（000001 沪指 vs 000001 平安银行）
    if p3 in ("399",) or p2 == "88":
        return AssetClass.INDEX
    if p3 in _INDEX_PREFIX3:
        if mk == "sh" and p3 == "000":
            return AssetClass.INDEX      # 沪市 000xxx = 指数
        if mk == "sz" and p3 == "000":
            return AssetClass.STOCK      # 深市 000xxx = 股票

    # ETF / LOF
    if p3 in _ETF_PREFIX3:
        return AssetClass.ETF

    # 股票
    if p2 in _STOCK_PREFIX2:
        return AssetClass.STOCK

    # 北交所 8xxxxx / 4xxxxx / 920xxx
    if p2 in ("43", "83", "87", "88") or p3 == "920":
        return AssetClass.STOCK

    raise UnitError(f"无法归类的代码段: {code}（market={market!r}）")


# ── 价格倍率 ──────────────────────────────────────────────────────
PRICE_DIVISOR = {
    AssetClass.STOCK: 100,
    AssetClass.ETF: 1000,
    AssetClass.CB: 10000,
    AssetClass.INDEX: 100,
}


def price_divisor(ac: AssetClass) -> int:
    if ac is AssetClass.UNKNOWN:
        raise UnitError("未知资产类别，拒绝猜倍率")
    return PRICE_DIVISOR[ac]


# ── 成交量换算（原始 → 本项目单位）────────────────────────────────
VOLUME_SCALE = {
    AssetClass.STOCK: 1,
    AssetClass.ETF: 1,
    AssetClass.CB: 10,       # 手 → 张
    AssetClass.INDEX: None,  # 不采信
}


def volume_scale(ac: AssetClass) -> int | None:
    """返回缩放系数；None 表示该类别的 amount/volume 不可信。"""
    return VOLUME_SCALE[ac]


@dataclass(frozen=True)
class Converted:
    """换算后的单条日线。单位：价格=元，成交量=股/份/张，成交额=元。"""
    date: int
    open: float
    high: float
    low: float
    close: float
    volume: int | None      # None = 该类不采信
    amount: float | None    # None = 该类不采信


def convert_day(raw, ac: AssetClass) -> Converted:
    """把 binary.RawDay 按类别换算成真实单位。

    指数量额口径（2026-10-22 对拍 tushare index_daily 实测）：
      - **沪市指数（000xxx.SH）**：vol 与 tushare 1:1、amount(raw)=元（÷1000=千元）✅ 可信
      - **深市指数（399xxx.SZ）**：vol/amount 比值随日期波动（3.1~7.1），
        属成分股统计口径差，**仍不采信**（返回 None）
      两市场行为不同，本函数按「宁可 None 不可错值」原则，
      统一返回原始值（调用方 ts.py 已按市场区分处理）；
      本函数的 INDEX volume/amount 输出 = raw 原值，**不做换算**。
    """
    div = price_divisor(ac)
    if ac is AssetClass.INDEX:
        return Converted(
            date=raw.date,
            open=raw.open / div, high=raw.high / div,
            low=raw.low / div, close=raw.close / div,
            volume=int(raw.volume),       # 原值透传；可信度由调用方按市场判断
            amount=float(raw.amount),     # 沪=元；深=口径不明
        )
    scale = volume_scale(ac)
    assert scale is not None
    return Converted(
        date=raw.date,
        open=raw.open / div, high=raw.high / div,
        low=raw.low / div, close=raw.close / div,
        volume=int(raw.volume) * scale,
        amount=float(raw.amount),
    )
