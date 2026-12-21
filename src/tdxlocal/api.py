"""api.py — 统一数据接口层（把 14 个解析模块收敛成一个标准出口）。

## 设计目标

本模块提供一套**鸭子类型**行情源契约（见下），`TdxBarsSource` 是参考实现。
任何下游系统把 `TdxBarsSource` 接进自己的 bars 链头即可，无需感知通达信
文件格式；换数据源只换这一层。

## 契约

```python
get_bars(symbol, *, period="1d", count=60) -> list[dict]
    # 每行: {"date": "YYYYMMDD", "open","high","low","close","volume","amount"}
    # 升序，取最后 count 根
    # 下游一般只需 date/high/low/close，本模块**多给** open/volume/amount（向后兼容）
get_ticks(symbols) -> dict          # 非本模块职责，返回 {}
get_price_bounds(symbols) -> dict   # 非本模块职责，返回 {}
```

## 三层接口

| 层 | 类/函数 | 用途 |
|---|---|---|
| **① 行情** | `TdxBarsSource` | 日线/分钟线，接下游 bars 链 |
| **② 元数据** | `TDXRegistry` | 名称/行业/板块/基金板块，一次加载常驻 |
| **③ 财务** | `TDXFinancials` | `gpcw` 多期 + `base.dbf` 当期 |

## 关键纪律

1. **只读** vipdoc 与 hq_cache，一行不写
2. **单位归一**：价格一律「元」，量一律「股」，额一律「元」
   （`.day` 里是分/百股/千元，转换在 `units.py` 已做，本层不再重复）
3. **不做未来函数**：`gpcw` 的 `date` 是**报告期不是公告日**，
   `financials()` 只按报告期返回，**调用方负责对齐 ann_date**
4. **市场判定以代码段为准**（段位表见 `infer_market`，历史上有
   50/52/53/55 沪基金段被误判 `.SZ` 的事故）

## 用法

```python
from tdxlocal.api import open_tdx

tdx = open_tdx()                       # 自动找默认路径
bars = tdx.bars("600000", count=60)    # 标准 bars
bars[0]     # {'date':'20260105','open':9.5,'high':9.6,...,'volume':...,'amount':...}

tdx.name_of("600000")                  # '浦发银行'
tdx.industries("600000")               # {'tdx':'T1001','sw':'X500102'}
tdx.blocks_of("600000")                # ['银行','沪企债',...]（概念+风格）
tdx.days("600000")                     # '20261020'
tdx.financials("600000")               # {期: {字段: 值}}  ← base.dbf + gpcw
```
"""
from __future__ import annotations

import struct
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Sequence

from ._coregate import core as _core
from . import units

__all__ = ["TDXClient", "open_tdx", "TdxBarsSource", "DEFAULT_ROOTS"]

# 默认安装根（按优先级；`TDXHOME` 环境变量显式指定时最先探测）
DEFAULT_ROOTS = (
    Path(r"D:\ProgramFiles\tdx"),
    Path(r"C:\ProgramFiles\tdx"),
    Path(r"D:\tdx"),
)

# 市场判定表（6/5/9/11 → SH；0/3/1/2 → SZ；4/8/920 → BJ）
# ⚠️ 200xxx 是**深 B**（实测 200011→.SZ），不能进 SH 表
_SH_PREFIX = ("60", "68", "50", "51", "52", "53", "55", "56", "58",
              "11", "90")           # 90 是沪 B
_BJ_PREFIX = ("43", "83", "87", "88", "920")


def infer_market(code: str) -> str:
    """裸码 → 'sh' / 'sz' / 'bj'（按代码段位表判定）。"""
    c = str(code).strip()
    if c.startswith(_BJ_PREFIX):
        return "bj"
    if c.startswith(_SH_PREFIX):
        return "sh"
    return "sz"


@dataclass(frozen=True)
class TdxRoots:
    install: Path

    @property
    def vipdoc(self) -> Path:
        return self.install / "vipdoc"

    @property
    def hq_cache(self) -> Path:
        return self.install / "T0002" / "hq_cache"

    @property
    def cw(self) -> Path:
        return self.vipdoc / "cw"


def _find_root(install: str | Path | None = None) -> TdxRoots:
    if install:
        p = Path(install)
        if (p / "vipdoc").is_dir():
            return TdxRoots(p)
        raise FileNotFoundError(f"{p} 下没有 vipdoc")
    env = os.environ.get("TDXHOME", "").strip()
    if env:
        p = Path(env).expanduser()
        if (p / "vipdoc").is_dir():
            return TdxRoots(p)
    for p in DEFAULT_ROOTS:
        if (p / "vipdoc").is_dir():
            return TdxRoots(p)
    raise FileNotFoundError(
        "找不到通达信安装目录，请传 install= 参数；已试: "
        + ", ".join(str(p) for p in DEFAULT_ROOTS))


class TDXClient:
    """通达信本地数据的统一入口。"""

    def __init__(self, install: str | Path | None = None,
                 *, lazy: bool = True):
        self.roots = _find_root(install)
        self._names: dict[str, Any] | None = None
        self._inds: dict[str, Any] | None = None
        self._blocks: dict[str, list[Any]] | None = None
        self._fund_blocks: list[Any] | None = None
        self._base: dict[str, Any] | None = None
        self._periods: list[str] | None = None
        if not lazy:
            self.warmup()

    # ── 懒加载 ─────────────────────────────────────────────
    def warmup(self) -> None:
        """预加载元数据（名称/行业/板块），首次调用约 0.2 秒。"""
        self._load_names()
        self._load_industries()
        self._load_blocks()

    def _load_names(self) -> dict[str, Any]:
        if self._names is None:
            self._names = _core().names.read_all_names(self.roots.hq_cache)
        return self._names

    def _load_industries(self) -> dict[str, Any]:
        if self._inds is None:
            p = self.roots.hq_cache / "tdxhy.cfg"
            rows = _core().blocks.read_industries(p) if p.is_file() else []
            self._inds = {r.code: r for r in rows}
        return self._inds

    def _load_blocks(self) -> dict[str, list[Any]]:
        if self._blocks is None:
            self._blocks = _core().blocks.read_all_blocks(self.roots.hq_cache)
        return self._blocks

    def _load_base(self) -> dict[str, Any]:
        if self._base is None:
            p = self.roots.hq_cache / "base.dbf"
            rows = _core().dbf.read_base_dbf(p) if p.is_file() else []
            self._base = {r.code: r for r in rows}
        return self._base

    # ── ① 行情 ─────────────────────────────────────────────
    def bars(self, symbol: str, *, period: str = "1d",
             count: int = 60, market: str | None = None) -> list[dict[str, Any]]:
        """标准 bars。period: '1d' / '5m' / '1m'。

        market: 显式指定市场（'sh'/'sz'/'bj'），**覆盖**按代码段推断。
        必须用于 000001（沪指 vs 平安银行）这类跨市场同码场景：
        ts_code 后缀是唯一可靠依据（`000001.SH` 是沪指，`000001.SZ` 是平安银行）。
        返回升序，最后 count 根；每行含 date/open/high/low/close/volume/amount。
        **单位已归一**：价格元、量股、额元。
        """
        raw_sym = str(symbol).strip()
        code = raw_sym.split(".")[0]
        # ts_code 带显式后缀（.SH/.SZ/.BJ）时优先于代码段推断
        suffix = (raw_sym.split(".")[1].lower()
                  if "." in raw_sym and raw_sym.split(".")[1].lower()
                  in ("sh", "sz", "bj") else None)
        mk = (market or suffix or infer_market(code)).lower()
        if period == "1d":
            p = self.roots.vipdoc / mk / "lday" / f"{mk}{code}.day"
            if not p.is_file():
                return []
            ac = units.classify(code, mk)
            raw = _core().binary.read_day_file(p)
            # 深市指数量额与成分股统计相关（比值 3.1~7.1 波动，非固定倍率）
            # ⇒ 宁可 None，也不要把原始值当「元/股」透传。
            sz_index = ac is units.AssetClass.INDEX and mk == "sz"
            is_index = ac is units.AssetClass.INDEX
            out = []
            for r in raw[-count:]:
                v = units.convert_day(r, ac)
                out.append({
                    "date": str(r.date),
                    "open": v.open, "high": v.high,
                    "low": v.low, "close": v.close,
                    "volume": None if sz_index else v.volume,
                    "amount": None if sz_index else v.amount,
                    # 指数/板块的 reserved 是市场宽度：低 16 位涨、高 16 位跌。
                    # 个股该字段恒为 0x00010000，故只在指数上输出。
                    "up_count": (r.rsv & 0xFFFF) if is_index else None,
                    "down_count": ((r.rsv >> 16) & 0xFFFF) if is_index else None,
                })
            return out
        if period in ("5m", "1m"):
            sub = "fzline" if period == "5m" else "minline"
            pat = f"{mk}{code}.lc5" if period == "5m" else f"{mk}{code}.lc1"
            p = self.roots.vipdoc / mk / sub / pat
            if not p.is_file():
                return []
            raw = _core().binary.read_min_file(p)
            out = []
            for r in raw[-count:]:
                y, mo, d = _core().binary.decode_minute_date(r.date_raw)
                out.append({
                    "date": f"{y:04d}{mo:02d}{d:02d}",
                    "time": int(r.minute_raw),
                    # ⚠️ 分钟线价格**已是元**，不能再除日线倍率（实测：
                    # 600000 raw 9.16 /
                    # 510300 raw 4.685 / 113066 raw 139.46 都直接是元）
                    "open": float(r.open), "high": float(r.high),
                    "low": float(r.low), "close": float(r.close),
                    "volume": r.volume, "amount": r.amount,
                })
            return out
        return []

    def days(self, symbol: str) -> str | None:
        """最新日线的日期（YYYYMMDD），无数据返回 None。"""
        b = self.bars(symbol, count=1)
        return b[-1]["date"] if b else None

    def bars_adjusted(self, symbol: str, *, adjust: str = "qfq",
                      count: int = 60) -> list[dict[str, Any]]:
        """复权 bars。adjust: 'qfq' / 'hfq' / 'none'。

        ⚠️ `gbbq` 是**整文件**记录（204,990 行 / 6,759 只），必须按代码筛选。
        """
        raw = self.bars(symbol, count=count)
        if adjust == "none" or not raw:
            return raw
        full = self.bars(symbol, count=100000)      # 复权需全历史
        if not full:
            return []
        dates = [int(r["date"]) for r in full]
        closes = [r["close"] for r in full]
        qx = self.roots.hq_cache / "gbbq"
        if not qx.is_file():
            return raw
        code = str(symbol).strip().split(".")[0]
        events = _core().gbbq_events_for(qx, code)   # 走索引缓存，不全表解析
        if not events:
            return raw
        res = (_core().build_qfq(dates, closes, events) if adjust == "qfq"
               else _core().build_hfq(dates, closes, events))
        adj = {str(d): c for d, c in zip(dates, res.adj_close)}
        out = []
        for r in full:
            rr = dict(r)
            if r["date"] in adj:
                rr["close"] = adj[r["date"]]
            out.append(rr)
        return out[-count:]

    # ── ② 元数据 ───────────────────────────────────────────
    def name_of(self, symbol: str) -> str:
        code = str(symbol).strip().split(".")[0]
        v = self._load_names().get(code)
        return v.name if v else ""

    def pinyin_of(self, symbol: str) -> str:
        code = str(symbol).strip().split(".")[0]
        v = self._load_names().get(code)
        return v.pinyin if v else ""

    def industries(self, symbol: str) -> dict[str, str]:
        code = str(symbol).strip().split(".")[0]
        v = self._load_industries().get(code)
        if not v:
            return {}
        return {"tdx": v.tdx_industry, "sw": v.sw_industry}

    def blocks_of(self, symbol: str, *, kind: str = "gn") -> list[str]:
        """反查某代码属于哪些板块。kind: 'gn' 概念 / 'fg' 风格 / 'zs' 指数 / 'all'。"""
        code = str(symbol).strip().split(".")[0]
        bl = self._load_blocks()
        kinds = ("gn", "fg", "zs") if kind == "all" else (kind,)
        out = []
        for k in kinds:
            for b in bl.get(k, ()):
                if code in b.codes:
                    out.append(b.name)
        return out

    def blocks(self, kind: str = "gn") -> dict[str, list[str]]:
        """全部板块 → {板块名: [代码]}。"""
        return {b.name: list(b.codes)
                for b in self._load_blocks().get(kind, ())}

    def fund_blocks(self) -> dict[str, list[str]]:
        if self._fund_blocks is None:
            p = self.roots.hq_cache / "jjblock.dat"
            self._fund_blocks = (_core().funds.read_jjblock(p)
                                 if p.is_file() else [])
        return {b.name: list(b.codes) for b in self._fund_blocks}

    def symbols(self, market: str | None = None) -> list[str]:
        """列出本地有日线的代码。market: None=全部 / 'sh' / 'sz' / 'bj'。"""
        out: list[str] = []
        mks = (market,) if market else ("sh", "sz", "bj")
        for mk in mks:
            d = self.roots.vipdoc / mk / "lday"
            if d.is_dir():
                out.extend(f.stem[2:8] for f in d.glob("*.day"))
        return sorted(set(out))

    # ── ③ 财务 ─────────────────────────────────────────────
    def periods(self) -> list[str]:
        """`gpcw` 可用报告期（升序，`YYYYMMDD` 字符串，仅本地存在的文件）。"""
        if self._periods is None:
            self._periods = [str(p)
                             for p in _core().financial.list_periods(self.roots.cw)]
        return self._periods

    def base_row(self, symbol: str) -> dict[str, Any] | None:
        """`base.dbf` 当期快照（金额已换算成元）。"""
        code = str(symbol).strip().split(".")[0]
        r = self._load_base().get(code)
        if r is None:
            return None
        return {k: v for k, v in r.__dict__.items()}

    def financials(self, symbol: str, *, periods: Sequence[str] | None = None
                   ) -> dict[str, dict[str, float]]:
        """多期财务字段 → {报告期: {字段: 值}}。

        ⚠️ **报告期不是公告日**：直接用于回测会引入未来函数。
        调用方必须自行对齐 `ann_date`。

        实现：每期文件读一次（`GpcwPeriod` 含全市场），取目标代码的槽位。
        单期 13 MB，148 期全量约需 20 秒 —— 建议传 `periods=` 限定范围。
        """
        code = str(symbol).strip().split(".")[0]
        want = list(periods) if periods else self.periods()
        fmap = _core().financial.load_field_map()
        out: dict[str, dict[str, float]] = {}
        for per in want:
            p = self.roots.cw / f"gpcw{per}.dat"
            if not p.is_file():
                continue
            try:
                gp = _core().financial.read_gpcw(p, with_field_map=False)
            except Exception:
                continue
            vals = gp.rows.get(code)
            if not vals:
                continue
            row: dict[str, float] = {}
            # fmap 形状：{槽位 int: 字段名 str}
            for slot, field in fmap.items():
                idx = int(slot)
                if idx < len(vals):
                    row[str(field)] = float(vals[idx])
            if row:
                out[str(per)] = row
        return out


class TdxBarsSource:
    """通用行情源鸭子类型适配器（可直接放进下游 bars 链头）。

    ```python
    src = TdxBarsSource(tdx)      # tdx = open_tdx()
    # 把 src 放进任何接受 get_bars() 契约的聚合源
    ```
    """

    def __init__(self, client: TDXClient):
        self.client = client

    def get_bars(self, symbol: str, *, period: str = "1d",
                 count: int = 60) -> list[dict]:
        return self.client.bars(symbol, period=period, count=count)

    def get_ticks(self, symbols: Sequence[str]) -> dict:
        return {}

    def get_price_bounds(self, symbols: Sequence[str]) -> dict:
        return {}


def open_tdx(install: str | Path | None = None, *,
             warmup: bool = False) -> TDXClient:
    """打开通达信本地数据（自动找安装目录）。"""
    c = TDXClient(install, lazy=not warmup)
    if warmup:
        c.warmup()
    return c
