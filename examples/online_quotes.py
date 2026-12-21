# -*- coding: utf-8 -*-
"""在线行情协议（examples/online_quotes.py）

前置：能连通达信行情服务器（公网 7709）。轮询纪律：单请求间隔 ≥2 秒，
不要高频轮询——协议客户端只做行情读取，不做爬取。

跑法：python examples/online_quotes.py
"""
from tdxlocal.pro import pro

try:
    # ① 五档盘口快照（≤60 只/批，协议上限）
    quotes = pro.realtime_quote(["600000", "000001"])
    for q in quotes[:2]:
        print(q["ts_code"], "价:", q.get("price"), "servertime:", q.get("servertime"))

    # ② 协议分钟 K（在线主源，解 fzline 冻结；升序取末 count 根）
    mins = pro.stk_mins(ts_code="600000.SH", freq="5min", count=10)
    print(f"\n600000.SH 5min {len(mins)} 根")
    if mins:
        print("最新一根:", mins[-1])

    # ③ 集合竞价撮合明细（9:15-9:25；非交易时段可能为空）
    auction = pro.call_auction("600000.SH")
    print(f"\n集合竞价 {len(auction)} 条")

    # ④ 除权除息事件（在线 0x000F）
    xdxr = pro.xdxr("600000.SH")
    print(f"\nxdxr {len(xdxr)} 条")
finally:
    pro.close()      # 释放在线连接
