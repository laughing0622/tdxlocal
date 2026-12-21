"""public.py — 开源友好接口（仿 mootdx 形态，只做增量增强）。

## 定位

对标 [mootdx](https://github.com/mootdx/mootdx) 的本地读取接口，**补齐它没做的部分**：

| 能力 | mootdx | 本库 |
|---|---|---|
| 日线 `.daily()` | ✅ | ✅ 同签名 |
| 分钟 `.minute()` / `.fzline()` | ✅ | ✅ 同签名 |
| 板块 `.block()` / `.block_new()` | ✅ | ✅ 同签名 |
| **财务 `financial()`** | ❌ | ✅ **增量** |
| **除权复权 `adjust()`** | ❌ | ✅ **增量** |
| **名称 `names()`** | ❌ | ✅ **增量** |
| **行业 `industry()`** | ❌ | ✅ **增量** |
| **基础表 `base()`** | ❌ | ✅ **增量** |
| **基金板块 `fund_blocks()`** | ❌ | ✅ **增量** |
| 统一 bars（带单位归一） | ❌ | ✅ **增量** |

## 设计原则

1. **不重造轮子**：与 PyPI 上的 pytdx/mootdx 形态兼容，只写它们缺的部分
2. **不强制 pandas**：核心返回 `list[dict]`；装 pandas 时可用 `.to_df` 辅助
3. **单一入口**：`reader(tdxdir=...)` 返回 `StdReader`，与 mootdx 一致
4. **诚实标注**：`.tn6`、`fundhold` 等未解项显式抛 `NotSupported`

## 用法

```python
from tdxlocal import reader

r = reader()                              # 自动找通达信目录
r = reader(tdxdir=r"D:\\ProgramFiles\\tdx")  # 显式指定

# ① 与 mootdx 对齐
r.daily("600000")                         # list[dict]
r.minute("600000")                        # 5分钟
r.fzline("600000")                        # 分时
r.block(group=True)                       # {板块: [代码]}

# ② 增量增强
r.financial("600000", period="20260630")  # 148 字段
r.adjust("600000", kind="qfq")            # 前复权
r.names()                                 # {代码: 名称}
r.industry("600000")                      # {'tdx':..., 'sw':...}
r.base("600000")                          # 当期快照
r.bars("600000", period="1d", count=60)   # 统一 bars（单位已归一）
```
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator, Sequence

from . import api

__all__ = ["StdReader", "reader", "get_stock_market", "NotSupported",
           "DEFAULT_TDXDIRS"]

DEFAULT_TDXDIRS = api.DEFAULT_ROOTS


class NotSupported(NotImplementedError):
    """该能力尚未解出（如加密文件），显式声明而不是静默返回空。"""


def get_stock_market(code: str) -> str:
    """裸码 → 'sh'/'sz'/'bj'。与 mootdx.get_stock_market 同义，但补齐沪基金段。"""
    return api.infer_market(code)


class StdReader:
    """标准市场本地读取器（mootdx.StdReader 兼容 + 增量增强）。

    参数与 mootdx 一致：`tdxdir` 是通达信安装根目录（含 vipdoc 与 T0002）。
    """

    def __init__(self, tdxdir: str | Path | None = None, **kwargs):
        # 兼容 mootdx 的多种传参名
        root = tdxdir or kwargs.get("tdx_dir") or kwargs.get("tdxdir_path")
        self._c = api.TDXClient(root)

    # ── 与 mootdx 对齐 ─────────────────────────────────────
    @property
    def tdxdir(self) -> Path:
        return self._c.roots.install

    def daily(self, symbol: str | None = None, **kwargs) -> Any:
        """日线。`symbol=None` 时返回可用代码列表。

        ⚠️ 与 mootdx 的差异：mootdx 默认返回 DataFrame；本库返回 `list[dict]`
        （不强制 pandas 依赖）。需要 DataFrame 用 `to_data()` 辅助。
        """
        if symbol is None:
            return self._c.symbols()
        return self._c.bars(symbol, period="1d",
                            count=int(kwargs.get("count", 100000)))

    def minute(self, symbol: str | None = None, suffix: int = 1, **kwargs) -> Any:
        """分钟线。suffix=1 → 1 分钟，suffix=5 → 5 分钟。"""
        if symbol is None:
            return []
        period = "1m" if suffix == 1 else "5m"
        return self._c.bars(symbol, period=period,
                            count=int(kwargs.get("count", 100000)))

    def fzline(self, symbol: str | None = None) -> Any:
        """分时（5 分钟线，通达信 fzline 目录）。"""
        if symbol is None:
            return []
        return self._c.bars(symbol, period="5m", count=100000)

    def block(self, symbol: str = "", group: bool = False, **kwargs) -> Any:
        """板块（概念）。group=True 返回 {板块名: [代码]}。"""
        bl = self._c.blocks("gn")
        if symbol:
            return self._c.blocks_of(symbol, kind="gn")
        return bl if group else list(bl)

    def block_new(self, name: str | None = None, symbol: list | None = None,
                  group: bool = False, **kwargs) -> Any:
        """新式板块（概念+风格+指数）。"""
        if symbol:
            return self._c.blocks_of(symbol[0] if symbol else "", kind="all")
        if name:
            return self._c.blocks("gn").get(name, [])
        out = {}
        for k in ("gn", "fg", "zs"):
            out.update(self._c.blocks(k))
        return out if group else list(out)

    # ── 增量增强 ───────────────────────────────────────────
    def bars(self, symbol: str, *, period: str = "1d",
             count: int = 60) -> list[dict]:
        """统一 bars（价元/量股/额元，升序）。"""
        return self._c.bars(symbol, period=period, count=count)

    def adjust(self, symbol: str, *, kind: str = "qfq",
               count: int = 60) -> list[dict]:
        """复权行情。kind: 'qfq' 前复权 / 'hfq' 后复权 / 'none'。"""
        return self._c.bars_adjusted(symbol, adjust=kind, count=count)

    def financial(self, symbol: str, *, period: str | None = None,
                  periods: Sequence[str] | None = None) -> dict:
        """财务字段（`gpcw`，148 个已定名字段）。

        ⚠️ `period` 是**报告期不是公告日**，直接回测会引入未来函数。
        """
        want = list(periods) if periods else ([period] if period else None)
        return self._c.financials(symbol, periods=want)

    def periods(self) -> list[str]:
        """可用财务报告期（升序）。"""
        return self._c.periods()

    def names(self, symbol: str | None = None) -> Any:
        """证券名称。无 symbol → 全量 {代码: 名称}。"""
        if symbol:
            return self._c.name_of(symbol)
        self._c.warmup()
        return {c: v.name for c, v in self._c._load_names().items() if v.name}

    def pinyin(self, symbol: str) -> str:
        return self._c.pinyin_of(symbol)

    def industry(self, symbol: str | None = None, *, source: str = "tdx") -> Any:
        """行业。source: 'tdx' 通达信 / 'sw' 申万。"""
        if symbol:
            v = self._c.industries(symbol)
            return v.get(source, "")
        self._c.warmup()
        out = {}
        for code, row in self._c._load_industries().items():
            v = row.tdx_industry if source == "tdx" else row.sw_industry
            if v:
                out[code] = v
        return out

    def base(self, symbol: str | None = None) -> Any:
        """`base.dbf` 当期财务快照（金额单位为**元**）。"""
        if symbol:
            return self._c.base_row(symbol)
        self._c._load_base()
        return list(self._c._base.values()) if self._c._base else []

    def fund_blocks(self, name: str | None = None) -> Any:
        """基金板块（`jjblock.dat`）。"""
        fb = self._c.fund_blocks()
        return fb.get(name, []) if name else fb

    def symbols(self, market: str | None = None) -> list[str]:
        return self._c.symbols(market)

    # ── 未解能力（诚实标注）──────────────────────────────
    def formula(self, *args, **kwargs):
        """公式导出包 `.tn6` —— 格式已解，但密钥由导出密码派生，离线不可得。"""
        raise NotSupported(
            "`.tn6` 格式已解（Blowfish-ECB），但密钥由导出密码派生，离线不可得。"
            "需在通达信里用导出时设置的密码解密，本库不保存也不推导该密码。")

    def fund_detail(self, *args, **kwargs):
        """基金持仓/信息/分红 —— 文件已确认加密（8B 分组 ECB），密钥未得。"""
        raise NotSupported(
            "fundhold/fundinfo/funddiv 已确认加密（8B 分组 ECB），密钥未得。"
            "详见 docs/FUNDS.md")

    def foreign_financial(self, market: str, *args, **kwargs):
        """美股/港股/三板财务 —— 确认加密，与 gpcw 不同构。"""
        raise NotSupported(
            "mgcwdata/hkcwdata/sbcwdata 确认加密，与 gpcw 不同构。详见 docs/FINDINGS.md F-006")


def reader(tdxdir: str | Path | None = None, **kwargs) -> StdReader:
    """工厂函数（与 mootdx.reader 同形）。"""
    return StdReader(tdxdir, **kwargs)


def to_data(rows: list[dict], **kwargs):
    """list[dict] → pandas.DataFrame（可选依赖，未装 pandas 时抛 ImportError）。

    与 mootdx.to_data 同义，便于从 mootdx 迁移。
    """
    try:
        import pandas as pd
    except ImportError as exc:
        raise ImportError("需要 pandas：pip install pandas") from exc
    return pd.DataFrame(rows, **kwargs)
