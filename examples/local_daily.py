# -*- coding: utf-8 -*-
"""本地日线读取（examples/local_daily.py）

前置：本机装有通达信客户端，vipdoc 可探测（或设 TDXHOME 环境变量）。
核心零第三方依赖；本例用到 pandas 时会检查。

跑法：python examples/local_daily.py
"""
from tdxlocal.pro import pro
from tdxlocal import reader

# ① tushare 形状：本地日线（9 列，单位已归一：价元/量股/额元）
rows = pro.daily(ts_code="600000.SH", start_date="20260901", end_date="20261221")
print(f"600000.SH 日线 {len(rows)} 条")
if rows:
    r = rows[0]
    print("首行:", {k: r[k] for k in ("trade_date", "open", "high", "low",
                                      "close", "vol", "amount")})

# ② 复权：前复权收盘（本地 gbbq，204,990 条除权记录走索引缓存）
adj = pro.adj_factor(ts_code="600000.SH")
print(f"adj_factor {len(adj)} 条（tushare 同形状）")

# ③ mootdx 兼容形状：统一 bars + 财务 + 名称
rd = reader()
bars = rd.bars("600000", period="1d", count=5)
print("统一 bars 5 条:", [b["date"] for b in bars])
print("名称:", rd.names("600000"))
fin = rd.financial("600000")            # gpcw 148 字段（独立交叉验证定名）
periods = sorted(fin, reverse=True)
if periods:
    latest = fin[periods[0]]
    keys = list(latest)[:5]
    print(f"财务 {periods[0]} 前 5 字段:", {k: latest[k] for k in keys})
