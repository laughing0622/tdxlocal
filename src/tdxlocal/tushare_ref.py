"""tushare_ref.py — tushare 作为权威基准的对拍（Q6）。

> 对拍纪律：**数据检验以 tushare 为准**（2026-10-21 定）。

## 关键：tushare 与本地 vipdoc 的单位口径**都不统一**，必须逐类对齐

以下全部为 2026-10-21 一手实测（见 `scripts/diag_firsthand.py`，不做任何循环反解）：

| 资产 | 本地 `raw_vol` | tushare `vol` | 本地 `amount` | tushare `amount` |
|---|---|---|---|---|
| 股票 | **股** | **手**（×100 才是股） | **元** | **千元** |
| ETF | **份** | **手**（×100 才是份） | **元** | **千元** |
| 转债 | **张** | **张**（相同） | **元×10** | **千元** |

实测比值：

```
600000 : raw_vol/ts_vol = 100.0000 ; 本地amount/ts_amt = 1.0000
510300 : raw_vol/ts_vol = 100.0000 ; 本地amount/ts_amt = 1.0000
113066 : raw_vol/ts_vol =   1.0000 ; 本地amount/ts_amt = 10.0000
```

⇒ **本地转债 amount 是 tushare 的 10 倍**（"手"计价而非"元"）。
  必须 ÷10 才能对齐；否则 Q6 会报 9.0 倍偏差（实测已发生，见 FINDINGS F-005）。

## 对拍前必须对齐三件事

1. **单位**：按上表换算（`LOCAL_AMOUNT_DIV` / `TS_VOL_MULT`）；
2. **复权**：本项目输出不复权，tushare `daily`/`fund_daily`/`cb_daily` 也是不复权 ⇒ 天然对齐；
3. **交易日历**：只比双方都有的日期，单边缺失单独统计（属 Q4 范畴）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .units import AssetClass, price_divisor

# 资产类别 → (tushare 接口名, 本地 amount 需除以的系数, tushare vol 需乘的系数)
# 本地 amount 一律换算到「元」；tushare vol 一律换算到「股/份/张」
CALIBER = {
    AssetClass.STOCK: ("daily", 1.0, 100),      # 本地额=元；ts vol=手→×100 股
    AssetClass.ETF: ("fund_daily", 1.0, 100),   # 同上
    AssetClass.CB: ("cb_daily", 10.0, 1),       # 本地额=元×10→÷10；ts vol=张
    AssetClass.INDEX: ("index_daily", None, None),   # 不采信
}
AMOUNT_UNIT_TO_YUAN = 1000.0     # tushare amount 一律千元


@dataclass
class Diff:
    date: int
    field: str
    local: float
    ref: float
    rel_diff: float


@dataclass
class RefCompare:
    symbol: str
    api: str
    n_common: int = 0
    n_local_only: int = 0
    n_ref_only: int = 0
    max_close_diff: float = 0.0
    max_volume_diff: float = 0.0
    max_amount_diff: float = 0.0
    diffs: list[Diff] = field(default_factory=list)

    def add(self, d: Diff) -> None:
        if len(self.diffs) < 50:
            self.diffs.append(d)


def _rel(a: float, b: float) -> float:
    if b == 0:
        return 0.0 if a == 0 else float("inf")
    return abs(a - b) / abs(b)


def compare_with_tushare(symbol: str, ac: AssetClass,
                         local_rows: Iterable,
                         ref_df,
                         *,
                         close_tol: float = 0.001,
                         vol_tol: float = 0.01,
                         amt_tol: float = 0.01) -> RefCompare:
    """把本地行与 tushare DataFrame 逐日比对（单位已按 CALIBER 对齐）。

    local_rows: 需有 date / close（原始整数）/ amount / volume 属性。
    ref_df    : tushare DataFrame，含 trade_date/open/high/low/close/vol/amount。
    """
    api, local_amt_div, ts_vol_mult = CALIBER[ac]
    res = RefCompare(symbol=symbol, api=api)
    if local_amt_div is None:
        return res

    div = price_divisor(ac)

    ref: dict[int, dict] = {}
    for _, row in ref_df.iterrows():
        d = int(str(row["trade_date"]).replace("-", "")[:8])
        ref[d] = {
            "close": float(row["close"]),
            "vol": float(row["vol"]) * ts_vol_mult,          # → 股/份/张
            "amount": float(row["amount"]) * AMOUNT_UNIT_TO_YUAN,   # → 元
        }

    local: dict[int, dict] = {}
    for r in local_rows:
        local[r.date] = {
            "close": r.close / div,
            "vol": float(r.volume),
            "amount": float(r.amount) / local_amt_div,       # → 元
        }

    common = set(local) & set(ref)
    res.n_local_only = len(set(local) - set(ref))
    res.n_ref_only = len(set(ref) - set(local))
    res.n_common = len(common)

    for d in sorted(common):
        for fld, tol in (("close", close_tol), ("vol", vol_tol), ("amount", amt_tol)):
            lv, rv = local[d][fld], ref[d][fld]
            rel = _rel(lv, rv)
            if fld == "close":
                res.max_close_diff = max(res.max_close_diff, rel)
            elif fld == "vol":
                res.max_volume_diff = max(res.max_volume_diff, rel)
            else:
                res.max_amount_diff = max(res.max_amount_diff, rel)
            if rel > tol:
                res.add(Diff(d, fld, lv, rv, rel))

    return res
