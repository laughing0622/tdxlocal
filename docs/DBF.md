# DBF.md — `base.dbf` 股票财务基础表（dBASE，已解）

> **状态**：✅ 完全解出。dBASE 是公开格式，无需破解。
> **代码**：`src/tdxlocal/dbf.py` · **映射**：`data/basedbf_field_map.json`
> **单测**：`tests/test_dbf.py`（10 例）· **实测时点**：2026-10-21

---

## 0. 一句话结论

**`T0002/hq_cache/base.dbf` 是 8,478 只股票的完整财务基础快照**（40 字段）。
这是本项目**唯一无需破解就能完全读出**的数据文件——因为 dBASE 是公开标准。

---

## 1. 文件结构（dBASE III 标准）

```
头 32 字节:
  0     u8    版本号 = 0x03（dBASE III）
  1-3   3B    最后更新 YYMMDD
  4-7   u32   记录数
  8-9   u16   头长度
  10-11 u16   记录长度
字段描述符（32 字节/个，0x0D 结束）:
  0-10  11B   字段名（ASCII，\0 填充）
  11    u8    类型（C字符 N数值 F浮点 D日期 L逻辑 M备注）
  12-15 u32   字段偏移
  16    u8    长度
  17    u8    小数位
记录区（每条 = 1 字节删除标志 + 各字段定长）
```

### 实测

```
4,079,232 B / 8,478 条 / 40 字段
记录长 481 B / 头长 1,313 B
最后更新 2026-10-14
数据区校验: 8,478 × 481 = 4,077,918 B ≈ 实际 4,077,919 B（差 1 字节为 EOF 标记）
```

---

## 2. ⚠️ 核心发现：金额单位是**千元**

`ZZC`（总资产）在 000001 上 = `6,028,785,152`。
与 `gpcw20260630` 的 `total_assets = 6,028,785,090,560` 对比：

```
6,028,785,152 × 1000 = 6,028,785,152,000  ≈  6,028,785,090,560   （比值 1.000）
```

⇒ **`base.dbf` 的金额字段一律是「千元」**，×1000 才是元。
`TZMGJZ`（每股净资产）与 `ZGG`（扣非 EPS）是**元/股**，不换算。

**这一条已由 15 个字段的比值 1.000 共同证实。**

---

## 3. ⚠️ 五个字段的拼音名会误导你

这是本次最重要的教训：**字段名是拼音缩写，但语义与拼音不符**。

| 字段 | 拼音像是 | **实测等于** | 样本 | 若按拼音理解的后果 |
|---|---|---|---|---|
| **`SHLY`** | 所得税 | **`income.n_income`（净利润含少数）** | 7/7 | 得 5~6 倍错值 |
| **`JLY`** | 净利润 | **`income.n_income_attr_p`（归母净利润）** | 7/7 | 与 SHLY 混淆 |
| **`ZYLY`** | 主营利润 | **`income.oper_cost`（营业成本）** | 7/7 | **符号相反**（成本 vs 利润） |
| **`BTSY`** | 补贴收益 | **`cashflow.n_cashflow_act`（经营现金流净额）** | 7/7 | 完全错的科目 |
| **`ZGG`** | 职工股 | **`fina_indicator.dt_eps`（扣非每股收益）** | 7/7 | 完全错的科目 |

> **`ZYLY` 最危险**：把它当「主营利润」用，会得到与真实利润**符号相反**的数。

---

## 4. 全部 21 个已确认字段

### 4.1 高置信（7/7 全对）

| base 字段 | 语义 | 单位 | gpcw 对应 |
|---|---|---|---|
| `ZZC` | 总资产 | 千元 | `balancesheet.total_assets` |
| `GDZC` | 固定资产 | 千元 | `balancesheet.fix_assets` |
| `WXZC` | 无形资产 | 千元 | `balancesheet.intan_assets` |
| `ZBGJJ` | 资本公积金 | 千元 | `balancesheet.cap_rese` |
| `JZC` | 股东权益（归母） | 千元 | `total_hldr_eqy_exc_min_int` |
| `ZYSY` | 营业收入 | 千元 | `income.revenue` |
| **`ZYLY`** | **营业成本** | 千元 | `income.oper_cost` |
| `YYLY` | 营业利润 | 千元 | `income.operate_profit` |
| **`BTSY`** | **经营现金流净额** | 千元 | `cashflow.n_cashflow_act` |
| `LYZE` | 利润总额 | 千元 | `income.total_profit` |
| **`SHLY`** | **净利润（含少数）** | 千元 | `income.n_income` |
| **`JLY`** | **归母净利润** | 千元 | `income.n_income_attr_p` |
| `WFPLY` | 未分配利润 | 千元 | `balancesheet.undistr_porfit` |
| `TZMGJZ` | 每股净资产 | **元/股** | `fina_indicator.bps` |
| **`ZGG`** | **扣非每股收益** | **元/股** | `fina_indicator.dt_eps` |

### 4.2 部分匹配（4~6/7，**需按行业复核**）

| base 字段 | 最佳匹配 | 样本 |
|---|---|---|
| `LDZC` | `balancesheet.total_cur_assets`（流动资产） | 4/7 |
| `LDFZ` | `balancesheet.total_cur_liab`（流动负债） | 4/7 |
| `CQFZ` | `balancesheet.minority_int`（少数股东权益） | 6/7 |
| `QTLY` | `balancesheet.accounts_receiv`（应收账款） | 4/7 |
| `TZSY` | `income.invest_income`（投资收益） | 6/7 |
| `SNSYTZ` | `balancesheet.inventories`（存货） | 4/7 |

> **为什么部分匹配**：银行/保险没有「流动/非流动」划分，`LDZC`/`LDFZ` 为空或口径不同。
> 使用前应**按行业筛选**。

### 4.3 未定名（保留原样）

`GJG` / `FQRFRG` / `FRG` / `BG` / `HG` / `LTAG` / `ZPG`（股本结构类，无 gpcw 对应字段可对拍）
`DY`（地域代码）/ `HY`（行业代码）/ `ZBNB` / `GDRS`（股东人数，大量为空）

---

## 5. 用法

```python
from tdxlocal.dbf import read_dbf, read_base_dbf

# 通用 dBASE
t = read_dbf(r"D:\ProgramFiles\tdx\T0002\hq_cache\base.dbf")
t.n_records        # 8478
t.fields           # [DbfField(name='SC', type='C', ...), ...]
t.rows()           # 原始字符串行

# base.dbf 语义层（金额已 ×1000 转元）
rows = read_base_dbf(r"...\base.dbf")
m = {r.code: r for r in rows}
r = m["000001"]
r.total_assets     # 6.028e12 元
r.net_income       # 净利润（含少数），注意不是所得税
r.oper_cost        # 营业成本，注意不是利润
r.bps              # 24.129 元/股
```

---

## 6. 与 gpcw 的分工

| 维度 | `base.dbf` | `gpcw*.dat` |
|---|---|---|
| 覆盖 | 8,478 只 | 每期 5,500+ 只 |
| 期数 | **1 期快照**（2026-10-14 更新） | **148 期历史** |
| 字段 | 40 | 584 槽（已定名 148） |
| 单位 | 千元 | 元 |
| 格式 | dBASE（公开） | 自研（需逆向） |
| 优势 | **最简单可读**；含股本结构、地域、行业 | 历史深度、字段更全 |

**建议**：`base.dbf` 用于**快速拿当前期概览 + 股本结构**；`gpcw` 用于**历史序列**。

---

## 7. 已知局限

| # | 局限 | 影响 |
|---|---|---|
| 1 | **只有 1 期快照**（非历史序列） | 做时间序列必须用 `gpcw` |
| 2 | 金额单位千元，与 `gpcw` 的元不同 | 混用会差 1000 倍 |
| 3 | 6 个字段仅 4~6/7 匹配 | 需按行业复核 |
| 4 | 17 个字段未定名 | 股本结构类无法对拍 |
| 5 | 无公告日 | PIT 受限（同 `gpcw`） |

---

## 变更记录

| 日期 | 变更 |
|---|---|
| 2026-10-21 | 建立本文：dBASE 格式解出；**确认金额单位为千元**；**21 个字段数值对拍确认**（15 个 7/7）；记录 5 个拼音名与语义不符的陷阱 |
