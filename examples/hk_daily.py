# -*- coding: utf-8 -*-
"""港股日线（examples/hk_daily.py）

前置：能连通达信扩展行情服务器（公网 7727）。
协议级第五条腿：无鉴权、无页面解析；腾讯兜底腿见 hk_fallback。

跑法：python examples/hk_daily.py
"""
from tdxlocal.pro import pro

try:
    # ① 港股日线（未复权；5 位 H 码或 tushare 形状 02318.HK）
    rows = pro.hk_daily(ts_code="02318.HK", start_date="20261001")
    print(f"02318.HK 日线 {len(rows)} 条")
    if rows:
        r = rows[-1]
        print("最新:", {k: r[k] for k in r if k in
                        ("trade_date", "open", "high", "low", "close", "vol")})

    # ② 港股五档快照
    q = pro.hk_quote("02318")
    print("\n五档快照:", None if q is None else
          {k: q[k] for k in list(q)[:6]})

    # ③ 指数日线（恒生主指数，market=27）
    idx = pro.hk_index_daily("HSI")
    print(f"\nHSI 指数日线 {len(idx)} 条")
finally:
    pro.close()
