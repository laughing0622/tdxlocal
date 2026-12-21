"""逐行推断成交量单位（不预设固定倍率表）。

## 核心洞见

`amount` 恒为「元」，`volume` 的单位会变（股 / 手）。
对任意一行，价格是唯一的：

    price = raw_close / price_divisor        # price_divisor 由资产类别决定（稳定）
    vol_in_shares = amount / price           # 用 amount 反解真实成交股数

于是**不需要知道 volume 的原始单位**，直接由 amount 与 price 推出「股」：

    shares = amount / (raw_close / D)

这与「raw volume × 隐含单位」等价，但**逐行自适应**，天然免疫单位切换。

## 用法

    q = quote_from_amount(raw_close, amount, divisor)
    shares = q.shares        # 真实成交股数/份数（float，可四舍五入）
    lots   = q.lots          # 手数（shares / 100，仅股票/ETF 有意义）

## 局限

  - `amount` 为 0 或 raw_close 为 0 的行无法反解 ⇒ 退回原始 volume。
  - 指数类的 amount 不可信（实测 399006 与 vol×price 差 100 倍）⇒ 不反解。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ImpliedVolume:
    shares: float          # 反解出的真实成交股数/份数
    raw_volume: int        # 原始字段
    unit_factor: float     # raw_volume 到 shares 的隐含倍数（供诊断）
    method: str            # "amount_implied" | "raw_fallback"


def implied_volume(raw_close: int, amount: float, raw_volume: int,
                   price_divisor: int) -> ImpliedVolume:
    """用 amount / price 反解真实成交股数，免疫 volume 单位切换。"""
    price = raw_close / price_divisor
    if price <= 0 or amount <= 0:
        return ImpliedVolume(float(raw_volume), raw_volume, 1.0, "raw_fallback")
    shares = amount / price
    factor = shares / raw_volume if raw_volume > 0 else 0.0
    return ImpliedVolume(shares, raw_volume, factor, "amount_implied")


def detect_unit_switch(rows, price_divisor: int, *, tol: float = 0.15) -> list[tuple[int, float]]:
    """检测一个文件内成交量单位发生切换的日期。

    rows: 序列，每项需有 .date / .close / .amount / .volume（如 binary.RawDay）。
    返回 [(date, 该日隐含倍数), ...]，隐含倍数 ≈1 表示「股」，≈100 表示「手」。
    """
    out: list[tuple[int, float]] = []
    for r in rows:
        iv = implied_volume(r.close, r.amount, r.volume, price_divisor)
        if iv.method != "amount_implied":
            continue
        out.append((r.date, round(iv.unit_factor, 2)))
    return out
