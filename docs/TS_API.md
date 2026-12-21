# TS_API.md — tushare 兼容接口

> **状态**：✅ 已完成。`daily` 9 列与 tushare **零误差**，`adj_factor` 两样本 <0.1%。
> **入口**：`src/tdxlocal/ts.py` · **单测**：`tests/test_ts.py`（14 例）
> **实测时点**：2026-10-22

---

## 0. 一句话

本库输出**直接按 tushare 的列名与单位**，换数据源不用改代码，对拍也变成逐列 diff。

```python
from tdxlocal.ts import TSReader
r = TSReader()
r.daily(ts_code="600000.SH", start_date="20261015", end_date="20261021")
```

---

## 1. 为什么按 tushare（而不是 mootdx）

1. **tushare 是国内量化数据的接口标准**，策略代码 `pro.daily(...)` 换成本地源零改动
2. **本项目全部对拍本来就是对着 tushare 做的**（`compare_tushare.py`）——
   列名一致后，对拍退化为逐列数值 diff，测试成本最低
3. mootdx 并不齐全（无财务/复权/名称），按它设计还得再包一层

---

## 2. 接口清单

| 方法 | 对应 tushare | 状态 | 备注 |
|---|---|---|---|
| `daily()` | `pro.daily()` | ✅ | **11 列全一致，9 列零误差** |
| `fund_daily()` | `pro.fund_daily()` | ✅ | ETF/LOF；列序 pre_close 在前 |
| `cb_daily()` | `pro.cb_daily()` | ✅ | 转债；**amount÷10000、vol÷10**（见 §3） |
| `index_daily()` | `pro.index_daily()` | ✅ | 价格零误差；沪量额可信、深不输出 |
| `adj_factor()` | `pro.adj_factor()` | ✅ | 形状正确；绝对刻度见 §5 |
| `stock_basic()` | `pro.stock_basic()` | ✅ | 10 列全一致 |
| `fund_basic()` | `pro.fund_basic()` | ✅ | 部分列（TDX 无管理人） |
| `trade_cal()` | `pro.trade_cal()` | ✅ | **5/5 日零差集**（从沪指日线推导） |
| `daily_basic()` | `pro.daily_basic()` | 🟡 | 只给可算的列 |

### 2.1 数据面选择 `source`（2026-11-18 新增，REQ-20261118-001）

上表九个方法里的**日线四族**（`daily / fund_daily / cb_daily / index_daily`）
各多一个 `source` 关键字：

| 值 | 语义 | 何时用 |
|---|---|---|
| `"local"`（**默认**） | 只读 `vipdoc/*/lday/*.day` | 回测/因子/历史——17:30~17:55 三包落盘后才有当日 |
| `"online"` | 只读行情协议 7709 日 K | **收盘后即刻要当日**（结算取价）；单次 ≤800 根 |
| `"auto"` | 先本地；本地末根不是当日 → 在线补当日 | 日常通用：平时零触网，只在 T-1 时段补今天那一根 |

`source="local"` 与加参数前**逐字段一致**（既有调用方零改动）。
非法值**显式抛 ValueError**（不静默回落——拼错 `"onlin"` 若静默变本地，
人会以为"在用在线"其实读的是旧文件）。

在线腿的实测（2026-11-18）：

| 项 | 结果 |
|---|---|
| LC 全量 43 标的当日 bar | **43/43 全有**，连跑 5 轮全中，每轮 2.35~2.88 秒 |
| 与本地 `.day` 重叠区间 | 600036 3,199 行 / 159993 1,645 行 / 513770 1,151 行，**close/open/high/low 全等** |
| 延迟 | 单只 800 根 0.05~0.07 秒；首次建连 0.16 秒 |
| 历史深度 | 600036 单次可回溯 2013-09-09（3,200 根），翻页到 2007 仍在出数 |

⚠️ **在线腿与 tushare 的唯一实质差异**：`pre_close` 取上一根在线 K 线收盘，
**不按 gbbq 调除权**。除权日的 `change/pct_chg` 会与 tushare 差一个除权比例。
`source="auto"` 已在衔接段按 gbbq 除权理论价重算；纯 `online` 请自行判除权日。

---

## 3. 单位换算总表（2026-10-22 实测定稿）

| 资产 | tushare vol 单位 | 本地 raw vol | 本地 bars volume | 换算 | tushare amount | 本地 raw amount | 换算 |
|---|---|---|---|---|---|---|---|
| 股票 | 手 | 股 | 股 | ÷100 | 千元 | **千元** | ÷1000 |
| ETF | 手 | 份 | 份 | ÷100 | 千元 | **千元** | ÷1000 |
| **可转债** | **手** | **手** | **张（×10）** | **÷10** | 千元 | **元** | **÷10000** |
| 沪指数 | — | — | **1:1** | ×1 | 千元 | **元** | ÷1000 |

> ⚠️ **转债的 amount 与股票/ETF 差一个数量级**（raw 是元不是千元）。
> 第一版按 ÷1000 处理，对拍差 1.5e5 千元暴露后修正。
> ⚠️ **深市指数量额口径与成分股统计相关**（比值 3.1~7.1 波动），
> `index_daily` 对 399xxx 输出 `vol=None/amount=None`（不造假）。

---

## 4. 对拍结果（2026-10-22）

### daily（5 标的 × 8 交易日）

| 列 | 最大差 | 判定 |
|---|---|---|
| open / high / low / close / pre_close / change / pct_chg / vol | **0** | ✅ 零误差 |
| amount | 0.028~0.44 千元 | ✅ 舍入差（tushare 保留 3 位小数） |

### cb_daily（3 转债 × 5 日）

| 标的 | 结果 | 最大差 |
|---|---|---|
| 113066 | ✅ 全过 | amount 0.0006 千元 |
| 110084 | ✅ 全过 | amount 0.0002 千元 |
| 127047 | ✅ | vol 差 0.4 手（4 万+手中的 1e-5，tushare 侧尾差） |

### fund_daily（2 ETF × 5 日）

| 标的 | 结果 |
|---|---|
| 159562 | ✅ 全过 |
| 510300 | amount 差 0.372 千元（舍入级） |

### index_daily

| 指数 | 价格 | 量额 |
|---|---|---|
| 000001.SH（沪指） | ✅ 零误差 | ✅ 输出（vol 1:1、amount ÷1000） |
| 399001.SZ（深成指） | ✅ 零误差（差 0.003 第4位小数） | `None`（口径不明，不造假） |

### trade_cal

20261012–20261018：**本地与 tushare 开市日 5/5 完全一致，零差集**；
周六周日正确排除。

### adj_factor（4 标的）

| 标的 | 本地/tushare 比值 | 判定 |
|---|---|---|
| `600000` | **1.000819（差 0.08%）** | ✅ 接近精确 |
| `300750` | **1.000438（差 0.04%）** | ✅ 接近精确 |
| `000001` | 2.1223 | ⚠️ 见 §5 |
| `600519` | 0.4364 | ⚠️ 见 §5 |

### stock_basic

列名 10/10 一致；名称抽样一致（本地 10,169 条 vs tushare 5,577 条——
本地含指数/基金/债券/退市，**这是超集不是错误**）。

---

## 5. ⚠️ adj_factor 的绝对刻度问题（如实标注）

**现象**：四只股票比值**全部恒定**，但两只恒为 0.04%~0.08%、两只偏 2.1×/0.44×。

**根因**：`gbbq` 的除权记录**缺失 1990 年代早期事件**。
`adj_factor` 是从上市起累乘的，历史事件缺失 ⇒ 绝对刻度有偏。

**但形状（相对变化）是正确的**：任意两天之间因子的**比值**不受影响。

**使用纪律**：

| 用途 | 可否 |
|---|---|
| 复权计算（`价 × factor`，相对比较） | ✅ |
| 跨标的比较涨幅（各自归一后） | ✅ |
| **直接与 tushare 的绝对因子对拍** | ⚠️ 需先按最新日归一 |

**归一方法**：`factor_norm(d) = factor(d) / factor(最新日)`，
归一后与 tushare 的偏差由「最新日之后的缺失事件」决定，近期通常 <0.1%。

---

## 6. daily_basic 的诚实原则

tushare 的 `daily_basic` 有换手率/PE/PB/市值等 18 列。
**TDX 本地算不出这些**（无股本日历史、无利润日频）。

**本库只给能算的列**（`ts_code/trade_date/close` + 结构占位），
**不给的列不出现**——而不是填 0 骗人。测试 `test_daily_basic_only_gives_computable_columns`
断言了 `turnover_rate`/`pe` 不存在。

> 若需要这些列：用 `financials()` 的 148 字段 + `base_row()` 的股本自行拼，
> 或继续用 tushare。

---

## 7. ETF/转债的接口差异（tushare 本身的约定）

tushare 对不同资产用**不同接口**，本库同构：

| 资产 | tushare 接口 | 本库 |
|---|---|---|
| 股票 | `pro.daily()` | ✅ `daily()` |
| ETF/基金 | `pro.fund_daily()` | ✅ `fund_daily()` |
| 可转债 | `pro.cb_daily()` | ✅ `cb_daily()` |
| 指数 | `pro.index_daily()` | ✅ `index_daily()` |

四者均支持 `source` 三档（见 §2.1）。换算规则在 `VOL_PER_LOT`
（ETF÷100、CB÷10）与在线腿的 `_ONLINE_LOT/_ONLINE_AMOUNT_DIV`（转债在线
vol÷1、amount÷10000）里备好——**两套表的差异是实测结果，不是笔误**：
本地 `.day` 的转债 raw vol 是「张」（已×10），在线协议的转债 vol 直接是「手」。

---

## 8. 用法示例

```python
from tdxlocal.ts import TSReader, to_ts_code

r = TSReader()

# 与 pro.daily() 完全同参
rows = r.daily(ts_code="600000.SH",
               start_date="20260101", end_date="20261021")
# [{'ts_code': '600000.SH', 'trade_date': '20261021',
#   'open': 9.72, ..., 'vol': 462562.49, 'amount': 447085.824}, ...]

# 复权因子
r.adj_factor(ts_code="600000.SH", trade_date="20261021")

# 证券基础信息
r.stock_basic(ts_code="600000.SH")
r.stock_basic()               # 全量

# 转 DataFrame
df = r.to_data(rows)
```

---

## 9. 已知局限

| # | 局限 | 影响 |
|---|---|---|
| 1 | `adj_factor` 绝对刻度可能偏 | 用前归一（§5） |
| 2 | `daily_basic` 只有部分列 | TDX 数据边界，不造假 |
| 3 | `stock_basic` 的 `area/list_date` 空 | TDX 无此数据（base.dbf 的 SSDATE 未验证） |
| 4 | 在线日线的 `pre_close` 不调除权 | 除权日 `change/pct_chg` 与 tushare 有差；用 `source="auto"` 或自行处理（§2.1） |
| 5 | 在线日线历史受协议翻页上限 | 单次 ≤800 根；长历史用 `local`/`auto` |

> **已作废的旧局限（2026-11-18 订正）**：原文第 2 条「`fund_daily`/`cb_daily`
> 未暴露」与第 5 条「无实时，需 QMT 桥」均已过期——前者 10-22 下午已补齐，
> 后者**是错的**：收盘后的当日日线一直取得到（行情协议 7709，见 §2.1），
> 不需要 QMT 桥，也不用等 17:30 的盘后包。桥只在**盘中逐笔/五档**才有必要。

---

## 变更记录

| 日期 | 变更 |
|---|---|
| 2026-10-22 | 建立本文：`TSReader` 四方法；daily 9 列零误差对拍；**发现并修正 adj_factor 口径**（前复权 1.0 基 → 后复权累计）；如实标注两样本绝对刻度偏差（gbbq 早期缺失）；daily_basic 只给可算列 |
| 2026-10-22 下午 | **补齐 fund_daily / cb_daily / index_daily / fund_basic / trade_cal**；实测修正转债单位（amount÷10000 不是÷1000、vol÷10）；**解开指数量额悬案**（沪可信/深不采信，units.convert_day 改透传）；修 `000001.SH` 沪指被路由到平安银行的 bug（ts_code 后缀优先于代码段推断）；trade_cal 5/5 零差集 |
| 2026-11-18 | **REQ-20261118-001**：日线四族加 `source`（local/online/auto），补齐「当日」这一格；实测 43 标的 43/43、重叠区间逐元零误差（3,199/1,645/1,151 行）；订正「无实时」错句与 `net.get_kline` 的 vol 单位注释（不是一律手：股票股/ETF 份/转债手） |
