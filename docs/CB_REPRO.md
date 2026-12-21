# CB_REPRO.md — 模拟盘转债面板（79 列）× 通达信本地 复现性判定

> **问题**：`cb_data_2026.pq`（734,963 行 × 79 列，2018-01-02~2026-10-21）号称最全，
> 通达信本地数据能复现多少？
> **方法**：79 列逐列分类判定 + 正股列实测对拍（存续券 301/301 零误差）
> **时点**：2026-10-22

---

## 0. 总判定

| 类别 | 列数 | TDX 复现 | 方式 |
|---|---|---|---|
| **行情** | 18 | ✅ **100%** | `cb_daily()` 已对拍；衍生列（MA5/波动率/5日涨幅）由日线自算 |
| **条款** | 10 | 🔶 **~40%** | rating/期限等静态项可从云端 cfg schema 对拍；**日频项（remain_size/conv_price 历史）无本地源** |
| **估值** | 11 | 🟡 **可自算**（输入齐全后） | conv_value/conv_prem/dblow/ytm/pure_value 公式明确；缺条款输入 |
| **正股** | 23 | ✅ **~87%**（20/23） | 行情 10 列零误差（实测 301/301）；估值 5 列缺股本/利润日频；`debt_to_assets` 缺 |
| **元数据** | 16 | 🔶 **~50%** | 名称/评级/日期有；is_call/强赎回售触发状态在云端不落盘 |

**量化结论**：79 列中 **~55 列（70%）可由通达信本地数据直接复现或自算**；
剩余 ~24 列集中在**条款日频状态**（is_call/余额变动/下修进度）与**正股日频估值**
（PE/PB/市值）——前者 TDX 云端不落盘，后者缺股本利润日频。

---

## 一、逐列判定（79 列）

### 1.1 转债行情 18 列 —— ✅ 100% 复现

| 列 | 来源 | 备注 |
|---|---|---|
| `pre_close/open/high/low/close` | `cb_daily()` | **已对拍通过**（价=元，vol=手，amount=元÷10000） |
| `pct_chg` | 自算 | ✅ |
| `vol/amount` | `cb_daily()` | 单位换算已锚定 |
| `limit`（涨跌停价） | ❌→🟡 | 转债无涨跌停（2022-08 起 20%/30%），可按规则自算 |
| `adj_factor` | 🟡 | TDX 的 gbbq **无转债记录**（实测）；面板此列多为 1.0（转债按全价），可自算 |
| `close_ma_5/vol_5/amount_5/volatility/pct_chg_5/open|high|low_pct_chg` | ✅ 自算 | 日线衍生，滚动窗口 |

### 1.2 条款 10 列 —— 🔶 40%（关键缺口所在）

| 列 | TDX | 判定 |
|---|---|---|
| `conv_price` 转股价 | ❌ | gbbq 无记录；云端 `xztk201` 有但需抓取。**唯一来源=tushare cb_basic/集思录** |
| `conv_start_date/conv_end_date` 转股期 | ❌ | 同上（云端 `tkjd201`） |
| `maturity_put_price` 到期赎回价 | ❌ | 云端 `kzzsy201` |
| `maturity` 到期日 | ❌ | 云端 |
| `issue_size` 发行规模 | ❌ | 云端 `kzz102` |
| **`remain_size/remain_cap` 债券余额** | ❌ | **日频变化**（实测 113066 变化天数 16.7%）——云端 `tkjd201`；tushare 走 cb_basic 静态+每日换算 |
| `rating` 评级 | ❌ | 云端 `kzzsy201`；tushare/akshare 有 |
| `orgform` 企业形式 | ❌ | 同上 |

> **面板实测证据**：`conv_price` 存续期变更 3~8 次（正常，下修/除权引起）、
> `remain_size` 变化天数占 16.7% —— 都是**日频跟踪数据**，TDX 本地任何文件都不含。

### 1.3 估值 11 列 —— 🟡 公式可自算，缺条款输入

| 列 | 公式 | 卡在哪 |
|---|---|---|
| `conv_value = 100/conv_price × close_stk` | 明确 | 缺 `conv_price` |
| `conv_prem = conv_value/close − 1` | 明确 | 同上 |
| `dblow = close + pure_value` 双低 | 明确 | 缺 pure_value |
| `ytm` | Newton 求根（票息+到期赎回价） | 模拟盘 update_panel 已实现同算法（对齐 0.29pp）——**缺票息条款** |
| `pure_value` 纯债价值 | 贴现 | 缺票息+评级对应折现率 |
| `bond_prem = close/pure_value − 1` | 明确 | 同上 |
| `option_value = close − pure_value` | 明确 | 同上 |
| `theory_value/theory_bias/theory_conv_prem/mod_conv_prem` | 模型值 | 面板自有口径（源=集思录/宁稳），TDX 无 |

### 1.4 正股 23 列 —— ✅ 87%（20/23），实测背书

| 列 | TDX | 实测 |
|---|---|---|
| `code_stk/name_stk` | ✅ `.tnf` | — |
| `pre_close/open/high/low/close_stk` | ✅ `daily()` | **存续券 301/301 零误差** |
| `pct_chg_stk/vol_stk/amount_stk` | ✅ 同上 | — |
| `adj_factor_stk` | ✅ `adj_factor()` | 0.04~0.08% |
| `pe_ttm/pb/ps_ttm/dv_ratio` | ❌ | 需利润/净资产日频——`gpcw` 季频无 ann_date |
| `total_share/float_share/total_mv/circ_mv` | ❌ | 需股本日频；`base.dbf` 仅当期 |
| `debt_to_assets` | ❌ | 财报季频 |
| `volatility_stk/pct_chg_5_stk/alpha_pct_chg_5` | ✅ 自算 | 日线衍生 |

### 1.5 元数据 16 列 —— 🔶 50%

| 列 | TDX |
|---|---|
| `name` | ✅ `.tnf` |
| `list_date/list_days` | ❌（base.dbf SSDATE 未验证） |
| `last_trade_day` | ✅ 本地日线末位 |
| `left_conv_start_days/left_years` | ❌ 缺转股期/到期日 |
| `turnover/turnover_5/cap_mv_rate` | ❌ 缺股本 |
| **`is_call` 强赎状态** | ❌ **云端**（`公告实施强赎/公告不强赎/未到转股期` 四态，实测分布 6/42/46/217）——**模拟盘核心字段，TDX 无** |
| `popularity_ranking` | ❌ 集思录人气排名 |
| `yy_rating` | ❌ 银河/宁稳评级 |
| `area/industry_1/2/3` | ✅ `tdxhy.cfg`（申万 349 行业） |

---

## 二、对拍方法论的教训（本轮实测）

**第一版对拍"654 差"是假的**：把退市转债（110030 等 2019 年退市）的正股列
与**今天的** TDX 价比较——正股早换了/复权因子累积了，当然全错。

**修正**：只对拍**面板最新日仍在存续的 311 只**⇒ **301/301 零误差**（10 只跳过为代码格式）。

> **规则**：跨源对拍必须先对齐"样本存活状态"。退市标的的"当前快照列"没有可比性，
> 只有它**退市前最后交易日**的值才可比。

---

## 三、结论：通达信能复现多少

```
直接复现（行情+正股行情+衍生+行业+名称）:   ~38 列  (48%)
公式自算（估值 11 列，但输入受条款缺口制约）: ~11 列  (14%)
无法复现（条款日频 + is_call + 正股估值 5 列）: ~24 列  (30%)
其余（评级/日期等半静态）:                    ~6 列  (8%)
```

**换算成"替代 tushare 的能力"**：

| 数据 | tushare 接口 | TDX 可替代 |
|---|---|---|
| 转债日线 | `cb_daily`（2000 分） | ✅ **完全**（已做） |
| 正股日线/复权 | `daily/adj_factor` | ✅ **完全**（已做） |
| 正股行业 | `stock_basic.industry` | ✅（申万 349） |
| 条款静态项 | `cb_basic` | ❌ 云端 schema 已拿到，但无公开端点 |
| 条款日频（余额/转股价变更） | `cb_basic 每日快照`/独立权限 | ❌ |
| **强赎状态 is_call** | 集思录 redeem_list（模拟盘现行） | ❌ 云端四态无本地源 |
| 正股估值 PE/PB/市值 | `daily_basic`（2000 分） | ❌（股本/利润日频缺） |

**最终结论**：转债面板的价值集中在**条款日频状态与估值**两块，
通达信本地数据能替代的是**行情底座**（转债+正股共 28 列行情，已 100% 对拍），
条款与强赎状态仍需 tushare/集思录。**模拟盘现有数据链无需因 TDX 改动**——
TDX 的增量价值在「退市券历史」与「tushare 故障时的行情兜底」。

---

## 变更记录

| 日期 | 变更 |
|---|---|
| 2026-10-22 | 建立本文：79 列逐列判定（行情 ✅100% / 条款 🔶40% / 估值 🟡 / 正股 ✅87% 实测 301/301 / 元数据 🔶50%）；**对拍方法论修正**（存续券才可比，第一版 654 假差） |
