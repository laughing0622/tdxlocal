# FINANCIAL.md — 通达信专业财务数据 `gpcw*.dat`（已解，148 字段定名）

> **状态**：✅ 格式完全解出 + **148 个字段**交叉验证。
> **代码**：`src/tdxlocal/financial.py` · **映射**：`data/gpcw_field_map.json`
> **实测时点**：2026-10-21。**样本**：6 组 (股票,报告期) 组合。
> **单测**：`tests/test_financial.py`

---

## 0. 一句话结论

**`vipdoc/cw/` 下有 148 个 `gpcw<YYYYMMDD>.dat`，是按报告期的全市场财务表**（每个约 13 MB）。
格式已完全解出；经 tushare 交叉验证定名 **148 个字段**（三大表 + 指标全覆盖）。

> ⚠️ 这**推翻了**早前「`cw` 目录不是财务数据」的说法 —— 被证伪的是 `gp<mk><code>.dat` 那批（9,404 个），
> 而 `gpcw*` 这批（148 个）**才是真正的财务数据**。两者同目录、不同命名、不同结构。

---

## 1. 目录里有两类文件（关键区分）

```
vipdoc/cw/   共 9,552 个 .dat
├─ gpcw<YYYYMMDD>.dat    148 个 / 每个约 13 MB    ← ★ 按期全市场财务表（本文）
└─ gp<mk><code>.dat      9,404 个                ← 单股序列，语义已证伪（见 FINANCE_IDS.md）
```

**为什么之前漏了**：`gp*` 有 9,404 个、`gpcw*` 只有 148 个，抽样时几乎必然抽到 `gp*`。
教训：**按文件名模式分组统计，不要只抽前几个**。

---

## 2. 文件结构（全量验证）

```
offset 0   u16  ver        = 1
offset 2   u32  date       报告期 YYYYMMDD（如 20260630）
offset 6   u32  count      股票数（如 5581）
offset 10  u16  nfields    = 11（含义未明，与实际 float 数不符，不可用）
offset 12  u32  rec_size   每只记录字节数（2336 = 584 × f32）
offset 16  4B   padding    = 0
offset 20  索引区  count × 11 字节：
              code(6 ASCII) + 0x00 + u32 offset
之后       数据区  rec_size 字节/只，全 f32（584 个槽位）
```

### 2.1 长度恒等式（核心判据）

```
20 + count × 11 + count × rec_size  ==  文件长度    差值 = 0
```

| 文件 | 长度 | count | rec_size | 恒等式 |
|---|---|---|---|---|
| `gpcw20231231.dat` | 13,098,627 | 5,581 | 2,336 | ✅ 差 0 |
| `gpcw20260630.dat` | 13,089,239 | 5,577 | 2,336 | ✅ 差 0 |

### 2.2 索引合法性

对 5,581 条索引逐条检查：代码是 6 位数字、offset 递增、不越界 ⇒ **0 处异常**。

---

## 3. 字段映射（148 个）

### 3.1 验证方法（三层）

1. **样本**：6 组 (股票, 报告期)，覆盖银行/白酒/零售多行业
2. **一对一贪心匹配**：相对差 < 0.5%，每个 tushare 字段只用一次
3. **唯一性去重**：同一字段若占多槽（同值无法区分）⇒ 保留信息量最大者，其余标 `ambiguous`
4. **值域合理性**：比率类绝对值中位 <1e5；金额类中位 ≥100 元；每股类 <1e4

- 样本：`000001@20260630` / `600000@20260630` / `600519@20260630` / `002264@20260630` / `000001@20251231` / `600519@20251231`
- 判据：≥2/6 样本匹配到同一字段，且全部样本中位相对差 <0.2%
- 值域校验：**0 个告警**（全部通过）
- 歧义标注：3 个槽位（149, 157, 301）

### 3.2 分层

| 级 | 判据 | 数量 | 用途 |
|---|---|---|---|
| **A** | votes≥5 且 中位差==0 | 5 | 可放心用 |
| **B** | votes≥3 | 130 | 可用，注意口径 |
| **C** | votes==2 | 13 | **需人工复核** |

### 3.3 字段全表（按来源表分组）

#### balancesheet（48 个）

| 槽 | 字段 | 级 | 中位差 |
|---|---|---|---|
| 7 | `money_cap` | B | 0.0000% |
| 8 | `trad_asset` | B | 0.0000% |
| 10 | `accounts_receiv` | B | 0.0000% |
| 11 | `prepayment` | B | 0.0000% |
| 12 | `oth_rcv_total` | B | 0.0000% |
| 16 | `inventories` | B | 0.0000% |
| 18 | `nca_within_1y` | C | 0.0000% |
| 19 | `oth_cur_assets` | B | 0.0000% |
| 20 | `total_cur_assets` | B | 0.0000% |
| 24 | `lt_eqt_invest` | B | 0.0000% |
| 25 | `invest_real_estate` | B | 0.0000% |
| 26 | `fix_assets` | B | 0.0000% |
| 27 | `cip` | C | 0.0000% |
| 32 | `intan_assets` | B | 0.0000% |
| 33 | `r_and_d` | C | 0.0000% |
| 34 | `goodwill` | B | 0.0000% |
| 35 | `lt_amor_exp` | B | 0.0000% |
| 36 | `defer_tax_assets` | B | 0.0000% |
| 37 | `oth_nca` | C | 0.0000% |
| 38 | `total_nca` | B | 0.0000% |
| 39 | `total_assets` | B | 0.0000% |
| 41 | `trading_fl` | B | 0.0000% |
| 43 | `accounts_pay` | C | 0.0000% |
| 45 | `payroll_payable` | B | 0.0000% |
| 46 | `taxes_payable` | B | 0.0000% |
| 49 | `oth_pay_total` | B | 0.0000% |
| 51 | `non_cur_liab_due_1y` | B | 0.0000% |
| 52 | `oth_cur_liab` | B | 0.0000% |
| 53 | `total_cur_liab` | B | 0.0000% |
| 55 | `bond_payable` | B | 0.0000% |
| 58 | `estimated_liab` | B | 0.0000% |
| 59 | `defer_tax_liab` | B | 0.0000% |
| 61 | `total_ncl` | B | 0.0000% |
| 62 | `total_liab` | B | 0.0000% |
| 63 | `total_share` | B | 0.0000% |
| 64 | `cap_rese` | B | 0.0000% |
| 65 | `surplus_rese` | B | 0.0000% |
| 66 | `treasury_share` | C | 0.0000% |
| 67 | `undistr_porfit` | B | 0.0000% |
| 68 | `minority_int` | B | 0.0000% |
| 71 | `total_hldr_eqy_inc_min_int` | B | 0.0000% |
| 72 | `total_liab_hldr_eqy` | B | 0.0000% |
| 267 | `ordin_risk_reser` | B | 0.0000% |
| 270 | `total_hldr_eqy_exc_min_int` | B | 0.0000% |
| 294 | `acct_payable` | C | 0.0000% |
| 295 | `accounts_receiv_bill` | B | 0.0000% |
| 297 | `oth_comp_income` | B | 0.0000% |
| 298 | `oth_eqt_tools` | B | 0.0000% |

#### income（25 个）

| 槽 | 字段 | 级 | 中位差 |
|---|---|---|---|
| 73 | `revenue` | B | 0.0000% |
| 74 | `oper_cost` | B | 0.0000% |
| 75 | `biz_tax_surchg` | B | 0.0000% |
| 76 | `sell_exp` | B | 0.0000% |
| 77 | `admin_exp` | B | 0.0000% |
| 79 | `fin_exp` | B | 0.0000% |
| 81 | `fv_value_chg_gain` | B | 0.0000% |
| 82 | `invest_income` | B | 0.0000% |
| 83 | `ass_invest_income` | B | 0.0000% |
| 84 | `n_oth_b_income` | B | 0.0000% |
| 85 | `operate_profit` | B | 0.0000% |
| 87 | `non_oper_income` | A | 0.0000% |
| 88 | `non_oper_exp` | A | 0.0000% |
| 91 | `total_profit` | B | 0.0000% |
| 92 | `income_tax` | B | 0.0000% |
| 94 | `n_income` | B | 0.0000% |
| 95 | `n_income_attr_p` | B | 0.0000% |
| 96 | `minority_gain` | B | 0.0000% |
| 133 | `continued_net_profit` | B | 0.0000% |
| 268 | `oth_compr_income` | B | 0.0000% |
| 269 | `t_compr_income` | B | 0.0000% |
| 303 | `rd_exp` | B | 0.0000% |
| 304 | `fin_exp_int_exp` | B | 0.0000% |
| 305 | `fin_exp_int_inc` | B | 0.0000% |
| 500 | `basic_eps` | B | 0.0000% |

#### cashflow（46 个）

| 槽 | 字段 | 级 | 中位差 |
|---|---|---|---|
| 80 | `oth_loss_asset` | C | 0.0000% |
| 97 | `c_fr_sale_sg` | B | 0.0000% |
| 99 | `c_fr_oth_operate_a` | B | 0.0000% |
| 100 | `c_inf_fr_operate_a` | B | 0.0000% |
| 101 | `c_paid_goods_s` | B | 0.0000% |
| 102 | `c_paid_to_for_empl` | B | 0.0000% |
| 103 | `c_paid_for_taxes` | B | 0.0000% |
| 105 | `st_cash_out_act` | B | 0.0000% |
| 106 | `n_cashflow_act` | B | 0.0000% |
| 107 | `c_disp_withdrwl_invest` | B | 0.0000% |
| 108 | `c_recp_return_invest` | A | 0.0000% |
| 109 | `n_recp_disp_fiolta` | B | 0.0000% |
| 111 | `oth_recp_ral_inv_act` | B | 0.0000% |
| 112 | `stot_inflows_inv_act` | B | 0.0000% |
| 113 | `c_pay_acq_const_fiolta` | B | 0.0000% |
| 114 | `c_paid_invest` | B | 0.0000% |
| 116 | `oth_pay_ral_inv_act` | C | 0.0000% |
| 117 | `stot_out_inv_act` | B | 0.0000% |
| 118 | `n_cashflow_inv_act` | B | 0.0000% |
| 122 | `stot_cash_in_fnc_act` | B | 0.0000% |
| 123 | `c_prepay_amt_borr` | C | 0.0000% |
| 124 | `c_pay_dist_dpcp_int_exp` | B | 0.0000% |
| 125 | `oth_cashpay_ral_fnc_act` | B | 0.0000% |
| 126 | `stot_cashout_fnc_act` | B | 0.0000% |
| 127 | `n_cash_flows_fnc_act` | B | 0.0000% |
| 128 | `eff_fx_flu_cash` | B | 0.0000% |
| 130 | `n_incr_cash_cash_equ` | B | 0.0000% |
| 131 | `c_cash_equ_beg_period` | B | 0.0000% |
| 132 | `c_cash_equ_end_period` | B | 0.0000% |
| 135 | `depr_fa_coga_dpba` | B | 0.0000% |
| 136 | `amort_intang_assets` | A | 0.0000% |
| 137 | `lt_amort_deferred_exp` | B | 0.0000% |
| 138 | `loss_disp_fiolta` | A | 0.0000% |
| 139 | `loss_scr_fa` | C | 0.0000% |
| 140 | `loss_fv_chg` | B | 0.0000% |
| 141 | `finan_exp` | B | 0.0000% |
| 142 | `invest_loss` | B | 0.0000% |
| 143 | `decr_def_inc_tax_assets` | B | 0.0000% |
| 144 | `incr_def_inc_tax_liab` | B | 0.0000% |
| 145 | `decr_inventories` | B | 0.0000% |
| 146 | `decr_oper_payable` | B | 0.0000% |
| 147 | `incr_oper_payable` | B | 0.0000% |
| 153 | `end_bal_cash` | B | 0.0000% |
| 154 | `beg_bal_cash` | B | 0.0000% |
| 155 | `end_bal_cash_equ` | B | 0.0000% |
| 156 | `beg_bal_cash_equ` | B | 0.0000% |

#### fina_indicator（29 个）

| 槽 | 字段 | 级 | 中位差 |
|---|---|---|---|
| 0 | `dt_eps` | B | 0.0000% |
| 1 | `eps` | B | 0.0305% |
| 2 | `undist_profit_ps` | B | 0.0000% |
| 3 | `bps` | B | 0.0095% |
| 4 | `capital_rese_ps` | B | 0.0000% |
| 158 | `current_ratio` | B | 0.0083% |
| 159 | `quick_ratio` | B | 0.0052% |
| 162 | `longdeb_to_debt` | C | 0.0941% |
| 163 | `currentdebt_to_debt` | B | 0.0005% |
| 166 | `assets_to_eqt` | B | 0.0763% |
| 171 | `ar_turn` | B | 0.0000% |
| 177 | `turn_days` | C | 0.0166% |
| 183 | `netprofit_yoy` | B | 0.0615% |
| 184 | `eqt_yoy` | B | 0.0111% |
| 186 | `assets_yoy` | B | 0.0122% |
| 188 | `op_yoy` | B | 0.0746% |
| 190 | `dt_netprofit_yoy` | B | 0.0000% |
| 193 | `op_of_gr` | B | 0.0557% |
| 195 | `cogs_of_sales` | B | 0.0019% |
| 198 | `netprofit_margin` | B | 0.0076% |
| 199 | `roa_dp` | B | 0.0137% |
| 201 | `grossprofit_margin` | B | 0.0054% |
| 205 | `profit_dedt` | B | 0.0000% |
| 206 | `ebit` | B | 0.0000% |
| 209 | `debt_to_assets` | B | 0.0036% |
| 210 | `ca_to_assets` | B | 0.0003% |
| 218 | `ocfps` | B | 0.0000% |
| 224 | `cfps` | B | 0.0000% |
| 280 | `roe_waa` | B | 0.0000% |

---

## 4. 用法

```python
from tdxlocal.financial import read_gpcw, list_periods, load_field_map

# 列出所有报告期（148 期）
periods = list_periods(r"D:\ProgramFiles\tdx\vipdoc\cw")

# 读一期
gp = read_gpcw(r"D:\ProgramFiles\tdx\vipdoc\cw\gpcw20260630.dat")
gp.rows["000001"]                       # 584 个 float 原始槽位
gp.get("000001", 39)                    # 按槽位取 = 总资产
gp.get_named("000001", "balancesheet.total_assets")   # 按名字取
```

---

## 5. 已知局限

| # | 局限 | 影响 |
|---|---|---|
| 1 | 584 槽只定名 148 个（25.3%） | 已知字段够用；其余待续 |
| 2 | 13 个 C 级（votes=2） | 使用前复核 |
| 3 | 3 个槽位同值歧义 | 已标 `ambiguous_slots`，不强行定名 |
| 4 | 定名靠「数值匹配」，未逐字段核对**口径** | 金额类可信度高（误差 0），比率类需注意 |
| 5 | `nfields=11` 含义未解 | 不影响解析（用 `rec_size/4`） |
| 6 | **`date` 是报告期，不是公告日** | ⚠️ 回测直用会引入未来函数 |

---

## 6. ⚠️ PIT 限制（必须记住）

**`gpcw` 的 `date` 是报告期（如 0630），不是公告日。**

做回测若直接用，会引入**未来函数** —— **回测纪律明令禁止**
（「财务/公告数据用公告日对齐，不用报告期对齐；PIT 未验证的财务字段一律禁入回测」）。

**正确用法**：用 tushare `ann_date` 或自有公告日表做对齐后再入回测。

---

## 7. 价值

| tushare 工作流的缺口 | 本模块 |
|---|---|
| 财务靠 tushare **单源** | ✅ **148 期 × 5,500 只的全量历史财务**，完全本地 |
| 财报季限流 / 接口变更 | ✅ 不受影响 |
| 需要 PIT（按公告日对齐） | ⚠️ 本表按报告期，**不含公告日** — 须另配 |

---

## 变更记录

| 日期 | 变更 |
|---|---|
| 2026-10-21 | 建立：解出 `gpcw*.dat` 结构；34 个字段三重验证 |
| 2026-10-21 | **扩充到 148 个字段**：拉全 tushare 三表全字段 + 一对一贪心 + 唯一性去重 + 值域校验；标 3 个同值歧义 |

---

## 附：期数完整性核查（2026-10-22）

```
共 148 期，1988-12-31 ~ 2026-12-31（39 年）
报告期分布: Q1=36 / Q2=37 / Q3=36 / Q4=39
缺失 8 个季度：19880331 / 19880630 / 19880930 /
              19890331 / 19890630 / 19890930 / 19900331 / 19900930
```

**结论**：
1. **2019 年后完全连续，零缺失**。早期缺失系 A 股尚未建立，非数据问题。
2. ⚠️ **最新一期 `gpcw20261231` 是「未来报告期」**（当前 2026-10-22）。
   该期要么是空占位、要么是预测数 ⇒ **不得当已披露数据使用**。
   使用前必须按 `报告期 ≤ 当前日期` 过滤，否则引入未来数据（违反 G2）。
