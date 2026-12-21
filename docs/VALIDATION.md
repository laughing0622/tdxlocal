# VALIDATION.md — 数据检验方法（以 tushare 为准）

> **对拍纪律**：数据检验以 **tushare 为准**。
> 本文是「怎么验」的完整方法，判据正文仍是 `DATA_QUALITY.md`（Q1–Q6）。

---

## 0. 结论先行

**本地 vipdoc 与 tushare 在 15 个标的 × 30 个交易日上完全一致**（收盘/成交量/成交额偏差均为 `0.000000`）。

```
PASS 15 / FAIL 0 / 跳过或出错 0
```

这不是巧合——是**先对齐口径再比数字**的结果（见 §2）。不对齐直接比，会得到 9.0 倍偏差的假警报（实测已发生，见 `FINDINGS.md` F-005）。

---

## 1. 三层检验

| 层 | 方法 | 不依赖网络 | 能抓什么 |
|---|---|---|---|
| **L1 自洽** | Q1 单位自洽（`amount` 与 `close` 推同一价格刻度） | ✅ | 倍率错、单位错、量纲错 |
| **L2 结构** | Q2 OHLC / Q3 涨跌幅 / Q4 缺失 / Q5 复权恒等式 | ✅ | 字段损坏、序列断裂、复权算错 |
| **L3 权威** | **Q6 与 tushare 逐日对拍** | ❌ 需令牌 | 一切残留的口径/数值差异 |

**日常跑 L1+L2（快、免费）；入库前跑 L3（慢、耗额度）。**

---

## 2. ⚠️ 对拍前必须对齐口径（否则比出的是口径差，不是数据错）

tushare 与本地 vipdoc 的单位**都不统一**，必须逐类对齐。以下全部为 2026-10-21 一手实测
（`scripts/diag_firsthand.py`，只列原始字段，不做任何循环反解）：

| 资产 | 本地 `raw_vol` | tushare `vol` | 本地 `amount` | tushare `amount` | 对齐做法 |
|---|---|---|---|---|---|
| 股票 | **股** | **手** | **元** | 千元 | ts vol ×100；ts amount ×1000 |
| ETF | **份** | **手** | **元** | 千元 | ts vol ×100；ts amount ×1000 |
| 转债 | **张** | **张** | **元×10** | 千元 | **本地 amount ÷10**；ts amount ×1000 |

实测比值（无循环）：

```
600000 : raw_vol/ts_vol = 100.0000 ;  本地amount/ts_amt = 1.0000
510300 : raw_vol/ts_vol = 100.0000 ;  本地amount/ts_amt = 1.0000
113066 : raw_vol/ts_vol =   1.0000 ;  本地amount/ts_amt = 10.0000   ← 唯一差异点
```

⇒ **转债是本项目唯一需要特殊换算的类别**：本地 `amount` 是 tushare 的 10 倍。

### 另外两件必须对齐的事

| 项 | 对齐方式 |
|---|---|
| **复权** | 本项目输出不复权；tushare `daily`/`fund_daily`/`cb_daily` 也是不复权 ⇒ 天然对齐。若将来做复权对拍，须换 `*_adj` 或自行按 `adj_factor` 折算 |
| **交易日历** | 只比双方都有的日期；单边缺失单独统计（`n_local_only` / `n_ref_only`），不在 Q6 里判失败，属 Q4 |

---

## 3. 怎么跑

```powershell
# 常规对拍（默认 15 个样本标的，最近 30 日）
python scripts\compare_tushare.py

# 拉更长窗口
python scripts/compare_tushare.py --days 120

# 指定标的（code.market）
python scripts/compare_tushare.py --symbols 600000.sh,510300.sh,113066.sh

# 全市场（耗 tushare 额度，慎用）
python scripts/compare_tushare.py --full
```

**令牌**：`src/tdxlocal/creds.py` 走「注册表优先 → 环境回退」，只报长度不回显明文
（凭据纪律：日志只报长度不回显明文）。

**产出**：

```
reports/compare_<YYYYMMDD_HHMM>/
    report.json     机器可读（含 tolerance / caliber / summary / 每标的明细）
    diffs.csv       超阈明细（symbol, date, field, local, tushare, rel_diff）
```

退出码：`0` = 全部 PASS，`1` = 有 FAIL，`2` = 令牌缺失。

---

## 4. 容差

| 字段 | 容差 | 依据 |
|---|---|---|
| `close` | 0.1% | 实测偏差 0；留 0.1% 吸收四舍五入 |
| `volume` | 1% | 实测 0；转债个别日 0.0035%（四舍五入） |
| `amount` | 1% | 实测 0 |

> 容差定得紧是有意的：**实测偏差是 0**，容差越紧越能早发现漂移。
> 但也不要设为 0——float32 存储本身有精度损失。

---

## 5. 检验的「反例」保证

方法与代码都有「故意错必须被抓」的用例（`tests/test_tushare_ref.py`）：

| 注入的错误 | 期望 | 用例 |
|---|---|---|
| tushare 收盘价错 1% | 被抓（`close` diff） | `test_compare_stock_catches_price_mismatch` |
| 本地成交量漏乘 100 | 被抓（`vol` diff） | `test_compare_stock_catches_volume_mismatch` |
| 转债不做 ÷10 对齐 | 报 9.0 倍偏差 | `test_compare_cb_without_div10_would_fail` |
| 单边缺失日期 | 计入 `n_local_only`，不误判为失败 | `test_compare_counts_one_sided_dates` |
| 指数（amount 不可信） | 不产生比对结论 | `test_compare_index_is_not_compared` |

---

## 6. 当前状态与后续

| 项 | 状态 |
|---|---|
| 15 标的上限样本 × 30 日 | ✅ 全 PASS（偏差 0） |
| 全市场对拍 | ⬜ 未跑（耗额度，建议分批） |
| 长窗口（>1 年） | ⬜ 未跑 |
| 复权后对拍 | ⬜ 待 M4（需先做 gbbq 复权） |
| 分钟线对拍 | ⏸ 挂起（本地 fzline 冻结在 2026-08-31） |

**建议节奏**：每次更新数据后跑一次默认样本（15 标的 × 30 日，约 15 次 API 调用），
每月跑一次长窗口；全市场只在怀疑大面积问题时跑。
