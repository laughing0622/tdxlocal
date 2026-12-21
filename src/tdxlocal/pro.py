# -*- coding: utf-8 -*-
"""pro.py — **统一数据门面**（对齐 tushare `pro_api()` 的使用姿势）。

## 命名标准（docs/UNIFIED_API.md 唯一正文）

1. **与 tushare 同目的接口同名**：`daily / fund_daily / cb_daily / index_daily /
   stk_mins / adj_factor / stock_basic / fund_basic / hk_daily / hk_basic /
   fund_nav / trade_cal / daily_basic / new_share / cyq_perf / cyq_chips…`
   ——tdx 标识在**包名**（`tdxlocal.pro`），方法名保持 tushare 形状，
   换数据源零改码。
2. **tushare 没有的能力**按同风格命名（动词_名词），语义与 tushare 可能
   混淆的加 `_tdx` 后缀：`realtime_quote / call_auction / f10 /
   daily_basic_tdx / dividend_tdx / index_member / block_index / xdxr`。
3. **诚实原则**：本地算不出/协议取不到的列**不出现**（同 ts.daily_basic），
   绝不填 0 骗人。

## 数据路由（offline 优先 / online 增量）

| 方法 | 离线（本地 vipdoc） | 在线（行情协议） |
|---|---|---|
| daily 族 / adj_factor / stock_basic / trade_cal | ✅ 主源 | — |
| stk_mins | 兜底（fzline 可能冻结） | ✅ 主源（协议分钟，实时新） |
| realtime_quote / call_auction / f10 / xdxr | — | ✅ |
| hk 族 / fund_nav | — | ✅ ExHq |
| daily_basic_tdx / index_member / new_share | zhb 缓存（data/zhb） | `update.py` 日更 |

## 用法

```python
from tdxlocal.pro import pro          # 模块级单例（同 ts.pro_api() 姿势）

pro.daily(ts_code="600000.SH", start_date="20261001", end_date="20261027")
pro.stk_mins(ts_code="600000.SH", freq="5min", count=240)
pro.realtime_quote(["600000", "000001"])
pro.hk_daily(ts_code="02318.HK", start_date="20261001")
pro.daily_basic_tdx(ts_code="600519.SH")     # PE_TTM/股息率/52周…
pro.index_member("中证2000")
pro.close()                                   # 释放在线连接
```
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ._coregate import core as _core
from .api import infer_market

if TYPE_CHECKING:  # pragma: no cover
    from tdxlocal_core import ExHqClient, HqClient

__all__ = ["ProAPI", "pro"]

def _data_root() -> Path:
    """数据目录（zhb 缓存、gbbq 索引等）的三级回退。

    1. 环境变量 `TDXLOCAL_DATA_DIR`（部署/只读环境显式指定）
    2. 包内 `tdxlocal/data/`（`pip install` 后随包分发）
    3. 源码树 `<repo>/data/`（开发时）

    [2026-10-28 修] 旧实现写死 `parents[2]`：源码树里对，`pip install` 后
    指向 `site-packages` 上一级，zhb 缓存与 gbbq 索引全部读不到。
    """
    env = os.environ.get("TDXLOCAL_DATA_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    here = Path(__file__).resolve()
    pkg_data = here.parent / "data"
    if pkg_data.is_dir():
        return pkg_data
    return here.parents[2] / "data"


_DATA_ROOT = _data_root()


class ProAPI:
    """统一门面。离线即时可用；在线子客户端懒建（首次用到才连）。"""

    def __init__(self, tdxdir: str | Path | None = None,
                 zhb_dir: str | Path | None = None):
        c = _core()
        self._ts = c.TSReader(tdxdir)
        self.offline: Any = self._ts._c
        self._zhb_dir = Path(zhb_dir) if zhb_dir else _DATA_ROOT / "zhb"
        self._hq: "HqClient | None" = None
        self._ex: "ExHqClient | None" = None
        self._zhb = None

    # ── 在线子客户端（懒建）──────────────────────────────
    def hq(self) -> "HqClient":
        if self._hq is None or not self._hq.connected():
            self._hq = _core().HqClient()
            self._hq.connect()
        return self._hq

    def ex(self) -> "ExHqClient":
        if self._ex is None or not self._ex.connected():
            self._ex = _core().ExHqClient()
            self._ex.connect()
        return self._ex

    def close(self) -> None:
        for c in (self._hq, self._ex):
            if c is not None:
                try:
                    c.close()
                except Exception:      # noqa: BLE001 关连接失败不该抛给调用方
                    pass
        self._hq = self._ex = None
        self._ts.close_online()        # daily(source="online"/"auto") 的协议连接

    # ══════════ ① 行情（tushare 同名，离线主源）══════════
    def daily(self, ts_code: str | None = None, **kw) -> list[dict]:
        """对应 `pro.daily()`。本地 .day（日更管线覆盖），9 列零误差对拍。

        `source="local"`（默认）/ `"online"`（行情协议，收盘后即有当日）/
        `"auto"`（本地历史 + 在线补当日）——见 `ts.daily` 与
        docs/UNIFIED_API.md §4.1。
        """
        return self._ts.daily(ts_code, **kw)

    def fund_daily(self, ts_code: str | None = None, **kw) -> list[dict]:
        """对应 `pro.fund_daily()`（ETF/LOF）。`source` 语义同 `daily`。"""
        return self._ts.fund_daily(ts_code, **kw)

    def cb_daily(self, ts_code: str | None = None, **kw) -> list[dict]:
        """对应 `pro.cb_daily()`（可转债）。`source` 语义同 `daily`。"""
        return self._ts.cb_daily(ts_code, **kw)

    def index_daily(self, ts_code: str | None = None, **kw) -> list[dict]:
        """对应 `pro.index_daily()`。`source` 语义同 `daily`。"""
        return self._ts.index_daily(ts_code, **kw)

    def close_online(self) -> None:
        """释放行情协议连接（离线路径不触网，无需调用）。

        `pro.close()` 会一并调用本方法；只想断开在线而保留离线缓存时用这个。
        """
        self._ts.close_online()
        if self._hq is not None:
            try:
                self._hq.close()
            except Exception:          # noqa: BLE001 关连接失败不该抛给调用方
                pass
            self._hq = None

    def adj_factor(self, ts_code: str | None = None, **kw) -> list[dict]:
        """对应 `pro.adj_factor()`（形状精确；绝对刻度先归一，见 TS_API §5）。"""
        return self._ts.adj_factor(ts_code, **kw)

    def trade_cal(self, **kw) -> list[dict]:
        """对应 `pro.trade_cal()`（沪指日线推导，5/5 零差集）。"""
        return self._ts.trade_cal(**kw)

    def stk_mins(self, ts_code: str | None = None, *, freq: str = "5min",
                 count: int = 240, symbol: str | None = None,
                 source: str = "auto") -> list[dict]:
        """对应 `pro.stk_mins()`：[{ts_code, trade_time, open, high, low,
        close, vol(股), amount(元)}]，升序取末 count 根。

        source: 'auto'（在线优先，本地 fzline 兜底）/ 'online' / 'local'。
        在线 = 协议分钟 K（**实时新**，解 fzline 冻结）；本地 = vipdoc fzline。
        """
        code = _core().from_ts_code(ts_code or symbol or "")
        if not code:
            return []
        cat = _core().TS_FREQ.get(freq)
        if cat is None:
            raise ValueError(f"freq 只支持 {sorted(_core().TS_FREQ)}")
        rows: list[dict] = []
        if source in ("auto", "online"):
            try:
                mk = {"sh": 1, "sz": 0, "bj": 2}[infer_market(code)]
                bars = self.hq().get_kline(mk, code, cat, 0,
                                           min(count, 800))
                # 协议 vol=手 → tushare stk_mins 单位=股（×100）
                rows = [{
                    "ts_code": _core().to_ts_code(code),
                    "trade_time": b["datetime"],
                    "open": b["open"], "high": b["high"],
                    "low": b["low"], "close": b["close"],
                    "vol": b["vol"] * 100, "amount": b["amount"],
                } for b in bars[-count:]]
            except Exception:
                if source == "online":
                    raise
                rows = []
        if not rows and source in ("auto", "local"):
            period = {"1min": "1m", "5min": "5m"}.get(freq)
            if period:
                bars = self.offline.bars(code, period=period, count=count)
                rows = [{
                    "ts_code": _core().to_ts_code(code),
                    "trade_time": f"{b['date']} {b['time']:04d}",
                    "open": b["open"], "high": b["high"],
                    "low": b["low"], "close": b["close"],
                    "vol": b["volume"], "amount": b["amount"],
                } for b in bars]
        return rows

    # ══════════ ② 实时/盘中（在线独占）══════════════════
    def realtime_quote(self, codes: list[str]) -> list[dict]:
        """五档盘口快照（tushare 无此接口；akshare realtime_quote 命名）。

        codes: 裸码或 ts_code，≤60 只/批（协议上限）。
        价格元；servertime=HHMMSS。
        """
        pairs = []
        for c in codes:
            code = _core().from_ts_code(c)
            pairs.append((infer_market(code), code))
        rows = []
        for i in range(0, len(pairs), 60):
            rows.extend(self.hq().get_quotes(pairs[i:i + 60]))
        for r in rows:
            r["ts_code"] = f"{r['code']}.{'SZ' if r['market'] == 0 else 'SH' if r['market'] == 1 else 'BJ'}"
        return rows

    def call_auction(self, ts_code: str) -> list[dict]:
        """集合竞价撮合明细 9:15-9:25（tushare 无；独立权限 ¥500/年档的替代）。

        [{time, price, matched(已撮合), unmatched(未匹配), side(B买队/S卖队)}]
        ⚠️ 非交易时段可能为空。
        """
        code = _core().from_ts_code(ts_code)
        mk = {"sh": 1, "sz": 0, "bj": 2}[infer_market(code)]
        return self.hq().get_call_auction(mk, code)

    def minute_data(self, ts_code: str, date: int | str | None = None
                    ) -> list[dict]:
        """分时（date=None 当日；给 date 为历史 YYYYMMDD）。"""
        code = _core().from_ts_code(ts_code)
        mk = {"sh": 1, "sz": 0, "bj": 2}[infer_market(code)]
        if date is None:
            return self.hq().get_minute_data(mk, code)
        return self.hq().get_history_minute_data(mk, code, date)

    def transaction_data(self, ts_code: str, date: int | str | None = None,
                         count: int = 1800) -> list[dict]:
        """逐笔成交（date=None 当日）。buyorsell: 0=B 1=S 2=撮合。"""
        code = _core().from_ts_code(ts_code)
        mk = {"sh": 1, "sz": 0, "bj": 2}[infer_market(code)]
        if date is None:
            return self.hq().get_transaction_data(mk, code, 0, count)
        return self.hq().get_history_transaction_data(mk, code, date, 0, count)

    def f10(self, ts_code: str, section: str | None = None) -> dict[str, str]:
        """F10 公司资料全文 {章节: 文本}（最新提示/公司概况/财务分析/股东研究…）。"""
        code = _core().from_ts_code(ts_code)
        mk = {"sh": 1, "sz": 0, "bj": 2}[infer_market(code)]
        return self.hq().get_f10(mk, code, section)

    def xdxr(self, ts_code: str, *, source: str = "online") -> list[dict]:
        """除权除息/股本变迁事件（在线 0x000F）。

        source='local' 走 gbbq 全量文件（离线；grain 相同但字段名不同）。
        """
        code = _core().from_ts_code(ts_code)
        if source == "local":
            from tdxlocal_core import gbbq_events_for
            qx = self.offline.roots.hq_cache / "gbbq"
            if not qx.is_file():
                return []
            return [vars(r) if hasattr(r, "__dict__") else dict(r._asdict())
                    for r in gbbq_events_for(qx, code)]
        mk = {"sh": 1, "sz": 0, "bj": 2}[infer_market(code)]
        return self.hq().get_xdxr_info(mk, code)

    # ══════════ ③ 基础信息 ══════════════════════════════
    def stock_basic(self, ts_code: str | None = None, **kw) -> list[dict]:
        """对应 `pro.stock_basic()`（本地超集 55,053 代码）。"""
        return self._ts.stock_basic(ts_code, **kw)

    def fund_basic(self, ts_code: str | None = None, **kw) -> list[dict]:
        """对应 `pro.fund_basic()`（部分列）。"""
        return self._ts.fund_basic(ts_code, **kw)

    def daily_basic(self, ts_code: str | None = None, **kw) -> list[dict]:
        """对应 `pro.daily_basic()`（只给可算列；PE/换手见 daily_basic_tdx）。"""
        return self._ts.daily_basic(ts_code, **kw)

    # ══════════ ④ 港股（ExHq 协议级，第五条腿）═══════════
    def hk_daily(self, ts_code: str | None = None, **kw) -> list[dict]:
        """对应 `pro.hk_daily()`（未复权；02318.HK 或 5 位 H 码）。"""
        return _core().HkReader(self.ex()).hk_daily(ts_code, **kw)

    def hk_basic(self) -> list[dict]:
        """港股主板代码表（全量扫描 ~2 分钟，建议走 update.py 缓存）。"""
        return _core().HkReader(self.ex()).hk_basic()

    def hk_quote(self, code: str) -> dict | None:
        """港股五档快照。"""
        return _core().HkReader(self.ex()).hk_quote(code)

    def hk_index_daily(self, code: str, **kw) -> list[dict]:
        return _core().HkReader(self.ex()).hk_index_daily(code, **kw)

    # ══════════ ⑤ 基金净值（ExHq 场外）═══════════════════
    def fund_nav(self, code: str | None = None, **kw) -> list[dict]:
        """对应 `pro.fund_nav()` 可给子集（单位净值**当日快照**；历史需 tushare）。

        ⚠️ 519 场外返回单位净值；511 债券 ETF 返净值（tdxrs FUND.md 口径）。
        """
        return _core().FundNavReader(self.ex()).fund_nav(code, **kw)

    # ══════════ ⑥ zhb 数据面（日更缓存）═════════════════
    def _pack(self):
        if self._zhb is None:
            self._zhb = _core().ZhbPack(self._zhb_dir)
        return self._zhb

    def daily_basic_tdx(self, ts_code: str | None = None, *,
                        trade_date: str | None = None) -> list[dict]:
        """全市场个股统计（zhb，tushare daily_basic 的 TDX 增强版）。

        列：ts_code/trade_date/pe_ttm/pe_static/dv_ratio(股息率%)/pct_chg/
        trend_days(连涨跌)/chg_5d/chg_10d/chg_20d/chg_60d/chg_ytd/
        amount(元,今日)/amount_prev/high_52w/low_52w/ipo_price/block_index。
        ⚠️ 字段可信度 L3（injoyai 10 只大市值股核验）；未核验字段不出现。
        """
        pack = self._pack()
        stat = {r["code"]: r for r in pack.stat()}
        stat2 = {r["code"]: r for r in pack.stat2()}
        codes = [from_ts_code(ts_code)] if ts_code else sorted(stat)
        out = []
        for c in codes:
            s = stat.get(c)
            if s is None:
                continue
            if trade_date and s["trade_date"] != trade_date:
                continue
            s2 = stat2.get(c, {})
            mk = infer_market(c).upper()
            out.append({
                "ts_code": f"{c}.{mk}",
                "trade_date": s["trade_date"],
                "pe_ttm": s["pe_ttm"], "pe_static": s["pe_static"],
                "dv_ratio": s["dv_ratio"], "pct_chg": s["pct_chg"],
                "trend_days": s["trend_days"],
                "chg_5d": s["chg_5d"], "chg_10d": s["chg_10d"],
                "chg_20d": s["chg_20d"], "chg_60d": s["chg_60d"],
                "chg_ytd": s["chg_ytd"],
                "amount": s2.get("amount"), "amount_prev": s2.get("amount_prev"),
                "high_52w": s2.get("high_52w"), "low_52w": s2.get("low_52w"),
                "ipo_price": s2.get("ipo_price"),
                "block_index": s2.get("block_index"),
            })
        out.sort(key=lambda r: r["ts_code"])
        return out

    def index_member(self, index_name: str) -> list[str]:
        """大指数成分 ts_code 列表（沪深300/创业板指/上证50/科创50 + 中证2000/1000/500/A500、国证2000…）。

        2026-11-09 扩展: zhb 盘后包 `spblock`（日更、无 400 上限）优先，返回空或
        该板块不在包内时回落客户端本地 `block_zs.dat`（指数板块 111 个；实测
        沪深300=300、创业板指=100、上证50=50、科创50=50，与 tushare `index_weight`
        同集合）。两条来源互补：中证2000 只在 zhb，沪深300 只在本地指数板块。
        """
        try:
            m = self._pack().index_members(index_name)
            if m:
                return m
        except Exception:
            pass
        zs = self._zs_members()
        if index_name in zs:
            return zs[index_name]
        return []

    def _zs_members(self) -> dict:
        """本地指数成分 {板块名: [ts_code]}（懒加载，一次常驻）。

        优先读日更管线落地的服务器版 `data/zsblock/block_zs.dat`（与 tushare
        当期成分一致）；该文件不存在时回落客户端 `hq_cache/block_zs.dat`
        （随客户端更新、可能滞后，见手册 §6）。
        """
        if getattr(self, "_zs_cache", None) is None:
            from tdxlocal_core import read_zs_dat
            out: dict = {}
            srv = _DATA_ROOT / "zsblock" / "block_zs.dat"
            cli = Path(self.offline.roots.hq_cache) / "block_zs.dat"
            p = srv if srv.is_file() else (cli if cli.is_file() else None)
            if p is not None:
                for b in read_zs_dat(p):
                    out[b.name] = [_core().to_ts_code(c) for c in b.codes]
            self._zs_cache = out
        return self._zs_cache

    # ══════════ ⑧ 板块结构化通道（绕开本地 400 上限）═════
    def block_list(self, block_type: int = 3, **kw) -> list[dict]:
        """板块列表（在线）。block_type：0/1=行业、3=概念、4=风格、5=地区。

        ⚠️ 本地 `block_*.dat` 与**服务器同名文件**都有 400 成员上限
        （实测本地 21 个板块顶格、服务器 26 个顶格）；要完整成分必须走这条。
        """
        return self.hq().get_block_list(block_type, **kw)

    def block_members(self, block_code: str, **kw) -> list[dict]:
        """板块成分（在线，不受 400 上限）。

        实测差距：一带一路 880594 本地 400 / 协议 **786**（漏 49%）；
        国防军工 539、物联网 518、光伏 522、5G概念 453、创投概念 463。
        """
        return self.hq().get_block_members(block_code, **kw)

    def spblock(self) -> list[dict]:
        """全部专业板块 [{name, codes(7位码)}]。"""
        return self._pack().spblock()

    def new_share(self) -> list[dict]:
        """新股申购（对应 `pro.new_share()` 可给子集）。"""
        return self._pack().xgsg()

    def block_index(self, ts_code: str) -> str | None:
        """个股 → 所属板块指数代码（880/881xxx；免名称匹配）。"""
        code = _core().from_ts_code(ts_code)
        return self._pack().block_index_map().get(code)

    def dividend_tdx(self, ts_code: str) -> list[dict]:
        """按**除权日**粒度的分红送转（gbbq 本地；tushare dividend 是报告期
        粒度且带 ann_date——**grain 不同**，对比时注意）。

        [{ts_code, ex_date, cash_div_per10, stk_div_per10, songzhuangu_per10,
        rights_price, pei_per10}]
        """
        code = _core().from_ts_code(ts_code)
        from tdxlocal_core import gbbq_events_for
        qx = self.offline.roots.hq_cache / "gbbq"
        if not qx.is_file():
            return []
        out = []
        for r in gbbq_events_for(qx, code):
            out.append({
                "ts_code": _core().to_ts_code(code),
                "ex_date": str(r.date),
                "cash_div_per10": r.dividend,
                "stk_div_per10": r.song + r.pei,
                "songzhuangu_per10": r.song,
                "pei_per10": r.pei,
                "rights_price": r.rights_price,
            })
        out.sort(key=lambda x: x["ex_date"], reverse=True)
        return out

    # ══════════ ⑦ 财务/筹码（离线）══════════════════════
    def financials(self, ts_code: str, **kw) -> dict[str, dict[str, float]]:
        """gpcw 148 字段财务（报告期粒度；**无 ann_date**，PIT 需调用方处理）。"""
        return self.offline.financials(_core().from_ts_code(ts_code), **kw)

    def cyq_perf(self, ts_code: str, *, window: int = 120) -> dict | None:
        """筹码衍生指标（对应 `pro.cyq_perf()`；自算，参数见 docs/CYQ.md）。"""
        from tdxlocal_core import cyq_perf as _cyq
        code = _core().from_ts_code(ts_code)
        r = _cyq(self.offline, code, window=window)
        if r:
            r["ts_code"] = _core().to_ts_code(code)
        return r

    def cyq_chips(self, ts_code: str, *, window: int = 120) -> dict | None:
        """筹码分布原始形态（对应 `pro.cyq_chips()`）。"""
        from tdxlocal_core import chips as _chips
        return _chips(self.offline, _core().from_ts_code(ts_code), window=window)


# 模块级门面（ts.pro_api() 同款姿势）——**懒构造**，不是 `pro = ProAPI()`。
#
# 为什么不用直接实例化：`ProAPI()` 会立刻解析通达信安装目录，于是
# `import tdxlocal.pro` 在没装通达信的机器上直接 FileNotFoundError。
# 后果是双重的：整个测试集无法 collect（不是 skip，是 Interrupted），
# "先 pip install 再决定用不用"的常规姿势也失效。
# 代理把探测推迟到第一次真正调用，import 保持零副作用。
class _LazyPro:
    """首次属性访问时才构造 ProAPI；此后行为与 ProAPI 完全一致。"""

    __slots__ = ("_impl",)

    def __init__(self) -> None:
        object.__setattr__(self, "_impl", None)

    def _instance(self) -> "ProAPI":
        impl = object.__getattribute__(self, "_impl")
        if impl is None:
            impl = ProAPI()
            object.__setattr__(self, "_impl", impl)
        return impl

    def __getattr__(self, name: str):
        return getattr(self._instance(), name)

    @property
    def __class__(self):                    # noqa: N805
        """让 `isinstance(pro, ProAPI)` 成立。

        懒代理的代价是 `type(pro)` 变成 `_LazyPro`；下游若用 `isinstance` 做
        能力判断会误判，故在这里把 `__class__` 指向 `ProAPI`。
        注意 `type(pro)` 仍是代理类型——要判"是不是代理"请用
        `type(pro) is _LazyPro`。
        """
        return ProAPI

    def __dir__(self):
        return dir(ProAPI)


pro = _LazyPro()
