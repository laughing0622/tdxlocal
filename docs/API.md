# API.md — 统一数据接口层

> **状态**：✅ 已完成，210 个测试全绿（其中 41 个专测本层）。
> **入口**：`src/tdxlocal/api.py` · **单测**：`tests/test_api.py`
> **实测时点**：2026-10-22

---

## 0. 一句话

14 个解析模块（日线/分钟/财务/除权/行业/板块/名称/基础表…）**收敛成一个入口**：

```python
from tdxlocal.api import open_tdx
tdx = open_tdx()
```

---

## 1. 为什么是这个形状（不是我自己设计的）

下游系统可用一套 `MarketDataPort` 鸭子类型契约（generic market_data 接口形状），
`LocalBarsSource` 是**鸭子类型**源。本层产出的 `TdxBarsSource`
**形状完全一致**，可以直接插进 `聚合行情源（generic）` 的 bars 链头，**不引入对具体下游系统的耦合**。

### 下游契约 vs 本层

| 项 | 下游 `LocalBarsSource` 形状 | 本层 `TdxBarsSource` |
|---|---|---|
| `get_bars(symbol, *, period="1d", count=60)` | ✅ | ✅ **同签名** |
| 返回键 | `date/high/low/close` | ✅ **全含**，另多给 `open/volume/amount` |
| `date` 格式 | `YYYYMMDD` 字符串 | ✅ 一致 |
| 排序 | 升序 | ✅ 一致 |
| `get_ticks` | `{}` | ✅ `{}` |
| `get_price_bounds` | `{}` | ✅ `{}` |

**多给的三个键是向后兼容的**：下游只取它要的四个，多余键被忽略。

---

## 2. 三层接口

### ① 行情 `bars()`

```python
tdx.bars("600000", count=60)                    # 日线
tdx.bars("510300", period="5m", count=240)      # 5 分钟
tdx.days("600000")                              # '20261021'
tdx.bars_adjusted("600000", adjust="qfq")       # 前复权
tdx.symbols("sh")                               # 沪市代码列表
```

**返回**（升序，取最后 count 根）：

```python
{'date': '20261021', 'open': 9.72, 'high': 9.76,
 'low': 9.61, 'close': 9.66,
 'volume': 46256249, 'amount': 447085824.0}
```

### ② 元数据

```python
tdx.name_of("600000")                # '浦发银行'
tdx.pinyin_of("600000")              # 'KCZZETFH'
tdx.industries("600000")             # {'tdx':'T1001', 'sw':'X500102'}
tdx.blocks_of("600000", kind="all")  # ['沪深300','大盘股',...]
tdx.blocks("gn")                     # 264 个概念板块 {名: [代码]}
tdx.fund_blocks()                    # 38 个基金板块
```

### ③ 财务

```python
tdx.periods()                                  # 148 期，升序
tdx.base_row("600000")                         # base.dbf 当期快照（元）
tdx.financials("600000", periods=["20260630"]) # {期: {148 个字段: 值}}
```

---

## 3. 单位归一（本层最重要的承诺）

| 量 | 单位 | 说明 |
|---|---|---|
| 价格 | **元** | 日线原始值需除倍率（stock÷100 / ETF÷1000 / CB÷10000）；分钟线**已是元** |
| 成交量 | **股** | 可转债「手→张」已在 `units.py` 换算 |
| 成交额 | **元** | `.day` 里是千元，已×1000 |

**自检恒等式**：`amount / (volume × close) ≈ 1.0`
实测 `600000` 最新一根 = **1.0006**，证明三个单位都归一了。

---

## 4. ⚠️ 两个必须知道的陷阱

### 陷阱 1：分钟线价格**已是元**，不能再除

这是本轮实测发现的，此前不知道：

| 代码 | 类别 | 日线原始 close | 分钟线原始 close | 分钟线 ÷ 日线除数 |
|---|---|---|---|---|
| 600000 | stock | 966.00 | **9.16** | 9.16 ✓ |
| 000001 | stock | 1141.00 | **11.72** | 11.72 ✓ |
| 510300 | etf | 4185.00 | **4.685** | 4.685 ✓ |
| 113066 | cb | 1343450 | **139.46** | 139.46 ✓ |

**分钟线的原始值直接就是元**。若按日线倍率再除，ETF 会得到 `0.004685`（错 1000 倍）。

### 陷阱 2：`gpcw` 的报告期**不是公告日**

`financials()` 只按报告期返回。**直接用于回测会引入未来函数**（报告期≠公告日）。
调用方必须自行对齐 `ann_date`。

另：最后一个报告期可能是**未来期**（如当前 2026-10-22，但存在 `20261231`），
使用前请按「报告期 ≤ 当前日期」过滤。

---

## 5. 市场判定表（按权威口径 `qmt_full_code`）

| 段 | 市场 |
|---|---|
| `60/68/50/51/52/53/55/56/58/11/20/90` | **SH** |
| `43/83/87/88/920` | **BJ** |
| 其它（`00/30/15/16/12`…） | **SZ** |

> 这张表**不能自己发明**。历史上曾有实现自持一份前缀表，
> 漏了 `50/52/53/55`（沪基金段），导致日线按错市场取数**静默无数据**（DEDUP B2 / C-6）。
> 本层直接照抄权威源，14 个样本全部对上。

---

## 6. 性能

| 操作 | 耗时 | 说明 |
|---|---|---|
| `open_tdx()` | **< 1 ms** | 懒加载，只验证目录 |
| 首次 `name_of()` | ~200 ms | 加载 `.tnf`（55,053 代码） |
| `warmup()` | ~250 ms | 预加载名称+行业+板块 |
| `bars(code, count=60)` | ~5 ms | 读单个 `.day` |
| `financials(code, 1 期)` | ~100 ms | 读 13 MB `gpcw` |
| `financials(code, 148 期)` | **~20 s** | ⚠️ 建议限定 `periods=` |

---

## 7. 用法示例

### 作为日线供给方

```python
from tdxlocal.api import TdxBarsSource, open_tdx
from （示例）generic market_data 接口 import 聚合行情源（generic）

tdx = open_tdx(warmup=True)
port = 聚合行情源（generic）(sources=[TdxBarsSource(tdx), xtdata_src])
bars = port.get_bars("600000", period="1d", count=60)
```

### 行业中性化分组

```python
tdx = open_tdx(warmup=True)
groups = {}
for code in tdx.symbols("sh")[:1000]:
    ind = tdx.industries(code).get("sw")
    if ind:
        groups.setdefault(ind, []).append(code)
```

### 剔除规则

```python
t = open_tdx(warmup=True)
blacklist = {"ST板块", "破净资产", "次新股"}
keep = [c for c in t.symbols("sh")
        if not (set(t.blocks_of(c, kind="fg")) & blacklist)]
```

---

## 8. 已知局限

| # | 局限 | 影响 |
|---|---|---|
| 1 | 分钟线冻结在 2026-08-31 | 需通达信客户端补数据 |
| 2 | `financials()` 全期约 20 秒 | 建议限定 periods |
| 3 | `bars_adjusted()` 前复权需读全历史 | 慢，建议缓存 |
| 4 | 无 `ann_date` | PIT 受限 |
| 5 | `get_ticks` 返回空 | 实时需 QMT 桥或 eltdx |

---

## 变更记录

| 日期 | 变更 |
|---|---|
| 2026-10-22 | 建立本文：三层接口落地；**发现分钟线价格已是元**（此前按日线倍率处理会错 1000 倍）；市场判定表按权威口径防重蹈 C-6；41 个单测 |
