"""tdxlocal — 通达信本地数据解析（开源友好，mootdx 兼容）。

## 一句话

读通达信本地文件（`vipdoc` + `T0002/hq_cache`），
**补齐 [mootdx](https://github.com/mootdx/mootdx) 没做的部分**：
财务、除权复权、名称、行业、基础表、基金板块。

## 快速开始

```python
from tdxlocal import reader

r = reader()                        # 自动找通达信安装目录
r.daily("600000")                   # 日线 list[dict]（与 mootdx 同签名）
r.financial("600000")               # 财务 148 字段  ← mootdx 没有
r.adjust("600000", kind="qfq")      # 前复权           ← mootdx 没有
r.names()                           # 全量代码→名称    ← mootdx 没有
r.industry("600000")                # 行业归属         ← mootdx 没有
```

## 与 mootdx 的差异（诚实声明）

| 项 | mootdx | 本库 |
|---|---|---|
| `.daily()` 返回 | DataFrame | **list[dict]**（不强制 pandas） |
| 财务/复权/名称/行业 | ❌ | ✅ |
| 单位归一（价元/量股/额元） | 部分 | ✅ 全量，有自检恒等式 |
| 分钟线价格倍率 | 有坑 | ✅ 已实测确认「已是元」 |

需要 DataFrame 时：`from tdxlocal import to_data; to_data(rows)`

## 设计纪律

- **只读**，一行不写
- **可复用就复用**：与 mootdx / pytdx（PyPI）形态兼容，本库只写它们缺的
- **未解项显式抛 `NotSupported`**，不静默返回空
"""

from .public import StdReader, NotSupported, get_stock_market, reader, to_data

__version__ = "0.2.0"

__all__ = [
    "reader", "StdReader", "NotSupported", "get_stock_market", "to_data",
    "__version__",
]
