# -*- coding: utf-8 -*-
"""holidays.py — 通达信官方休市日表（`needini.dat`）解析与交易日历。

## 为什么不用「沪指日线反推」

`ts.trade_cal()` 现在用上证指数日线的日期序列当日历：历史部分数学等价，但
**对将来无效**（未来的 K 线还不存在），且本地停更时日历跟着停。

`zhb.zip` 里带 `needini.dat`，是通达信自己的休市日表，**含未来若干年**：

```
[Holiday]
NUM=40
Y35=2025,0101,0128,0129,0130,0131,0203,0204,0404,...
Y36=2026,0101,0102,0216,0217,...,0925,1001,1002,1005,1006,1007,
Y37=2027,0101,0205,0208,0209,0210,0211,0212,0405,...
```

`Y<n>` 的 n 从 1 起对应 1991 年（`Y1=1991,...`），但**年份以行内第一个字段为准**，
不依赖 n 的偏移，避免表版本换序。

## 口径

交易日 = 周一至周五 **减去** 休市日。仅此两步，不做调休推断（表里已含调休安排，
例如 2026 年的 `0925` 是工作日休市、`0102` 是元旦连休）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

__all__ = ["HolidayTable", "load_holidays", "trade_days", "is_trade_day", "pretrade_date"]

_ROW = re.compile(r"^Y\d+\s*=\s*(\d{4})\s*,?(.*)$")
_MMDD = re.compile(r"^\d{4}$")


@dataclass
class HolidayTable:
    """年 → 休市日集合（MMDD）。"""

    by_year: dict[int, set[str]]

    def years(self) -> list[int]:
        return sorted(self.by_year)

    def closed(self, year: int) -> set[str]:
        return self.by_year.get(year, set())

    def covers(self, d: date) -> bool:
        return d.year in self.by_year


def load_holidays(path: str | Path) -> HolidayTable:
    """解析 `needini.dat`。文件缺失 ⇒ 抛 FileNotFoundError（不静默返回空表）。"""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(p)
    text = None
    for enc in ("gbk", "gb18030", "utf-8"):
        try:
            text = p.read_bytes().decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = p.read_bytes().decode("gbk", errors="replace")

    by_year: dict[int, set[str]] = {}
    for line in text.splitlines():
        m = _ROW.match(line.strip())
        if not m:
            continue
        year = int(m.group(1))
        days = {tok.strip() for tok in m.group(2).split(",")}
        by_year[year] = {d for d in days if _MMDD.match(d)}
    return HolidayTable(by_year)


def _d(s: str | int | date) -> date:
    if isinstance(s, date):
        return s
    t = str(s).strip().replace("-", "")
    return datetime.strptime(t, "%Y%m%d").date()


def is_trade_day(table: HolidayTable, day: str | int | date) -> bool:
    d = _d(day)
    if d.weekday() >= 5:
        return False
    return d.strftime("%m%d") not in table.closed(d.year)


def trade_days(table: HolidayTable, start: str | int | date,
               end: str | int | date) -> list[str]:
    """[start, end] 闭区间内的交易日（YYYYMMDD，升序）。"""
    a, b = _d(start), _d(end)
    if b < a:
        return []
    out: list[str] = []
    cur = a
    one = timedelta(days=1)
    while cur <= b:
        if is_trade_day(table, cur):
            out.append(cur.strftime("%Y%m%d"))
        cur += one
    return out


def pretrade_date(table: HolidayTable, day: str | int | date,
                  *, max_lookback: int = 30) -> str | None:
    """上一个交易日（YYYYMMDD）；回溯超过 max_lookback 返回 None。"""
    cur = _d(day) - timedelta(days=1)
    for _ in range(max_lookback):
        if is_trade_day(table, cur):
            return cur.strftime("%Y%m%d")
        cur -= timedelta(days=1)
    return None
