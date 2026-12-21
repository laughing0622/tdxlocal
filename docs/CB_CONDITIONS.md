# CB_CONDITIONS — 转债条款数据替代方案（零 miniqmt）

> 2026-10-22 实测定案。背景：面板 79 列中条款族 10 列仅 40% 可复现，此前评估的
> QMT `xtdata.bnd_*` 路线因 **miniqmt 被禁用（m01326）整体放弃**。
> 本文给出台式机现有免费/已付费渠道下的替代架构，全部接口已实测。

## 1. miniqmt 依赖项处置（放弃清单）

| 原 QMT 方案 | 状态 | 原因 |
|---|---|---|
| `bnd_get_conversion_price`（转股价变动） | **放弃** | xtdata 客户端必须连接 miniqmt 行情服务（端口 58610-58620），该服务已被禁止启用 |
| `bnd_get_call_info`（强赎） | **放弃** | 同上 |
| `bnd_get_put_info`（回售） | **放弃** | 同上 |
| `bnd_get_amount_change`（余额变动） | **放弃** | 同上 |
| `get_cb_info`（基本信息） | **放弃** | 同上 |
| userdata_mini 本地 DAT（111 只订阅券行情） | **放弃** | 覆盖 111/978 无价值，且行情已有 TDX 全历史 |

## 2. 替代渠道实测矩阵（2026-10-22 实测）

| 渠道 | 接口 | 实测 | 覆盖 | 补什么 |
|---|---|---|---|---|
| tushare | `cb_share` 转股结果 | **OK**（权限通过） | 全历史，123101 得 35 行、110059 得 100 行 | `remain_size` 日频推导 + **转股价观测锚点** |
| tushare | `cb_price_chg` 转股价变动 | DENY（付费 500 元/年档） | — | 用 §3 机械重建替代 |
| tushare | `cb_call` 强赎 | DENY（5000 积分档） | — | 用集思录替代（现有管线已在用） |
| tushare | `cb_rate` 票息 | DENY | — | 票息在 `bond_zh_cov_info.INTEREST_RATE_EXPLAIN` |
| akshare | `bond_cb_redeem_jsl` 集思录强赎（免登录） | **OK** 318 行 | 在市券全量 | `is_call` 四态 + 剩余规模快照 + 强赎触发价 |
| akshare | `bond_zh_cov_info` 东财个股条款 | **OK** 72 列 | 全部券（含退市） | 发行规模/票息说明/到期日/回售条款文本 |
| akshare | `bond_cb_adj_logs_jsl` 下修记录 | 部分可用（免登录仅 3 行样本） | 有限 | 下修事件覆盖不全，仅辅助 |
| 东财 F10 | `REMARK` | 无调价历史 | — | 不采用 |

## 3. 架构：三源合成条款日频

```
remain_size 日频   = cb_share: (issue_size − acc_convert_val) 逐日推进（元÷100=张）
                     交叉验证: jisilu redeem 剩余规模快照（|差|>1% 告警）
conv_price 日频    = 锚点采样 + 机械重建:
                     锚点  = cb_share 每行 convert_price（每次转股公告日都带当期转股价）
                     重建  = gbbq 除权机械调整 conv' = (conv − cash + 配股价×配股比)/(1+送+配)
                             （与 adjust.py 同一公式，正股除权必然带动转股价机械调整）
                     下修  = 机械调整解释不了的跳变 → 标 LOWER_RESET 事件（事件日来自
                             jisilu adj_logs 可见部分 + cb_share 锚点跳变检测）
is_call            = jisilu bond_cb_redeem_jsl（管线现有 _fetch_is_call 不动）
静态条款           = bond_zh_cov_info（票息/到期/回售/规模）
```

**关键洞察**：`cb_share` 的 `convert_price` 列是"每次公告当期转股价"的观测序列——
转股越活跃的券锚点越密，配合机械重建可拼出逐日转股价；全静默（从未转股）的券
锚点只有发行价，但这类券转股价只在除权时机械变动（用 gbbq 重建）或下修（事件稀少，
用锚点跳变+公告日核对）。

## 4. 数据单位实测口径

- `cb_share.issue_size / acc_convert_val`：**元**（123101=6.7e8 即 6.7 亿）
- `cb_share.convert_vol`：**股**（正股股数 = convert_val / convert_price）
- `remain_size(张) = (issue_size − acc_convert_val) / 100`（面值 100）
- `convert_ratio`：当日转股比例（小数，0.3856=38.56%）

## 5. 执行

- 探测脚本：`scripts/probe_cb_conditions{,2,3,4}.py`（权限矩阵+字段快照证据）
- 构建脚本：`scripts/build_cb_conditions.py`（`--sample` 3 券验证 / 全量默认面板 978 券，**全量请在收盘后跑**）

## 6. 覆盖预期 vs 面板缺口

| 面板缺口列 | 合成来源 | 预期覆盖 |
|---|---|---|
| `remain_size/remain_cap` | cb_share 推导 | 全历史日频（转股记录覆盖 100%） |
| `conv_price` 日频 | 锚点+机械重建 | 活跃券≈100%；静默券除权日全对、下修事件依赖公告 |
| `is_call` | jisilu（现状） | 不变 |
| 票息/回售/到期 | bond_zh_cov_info | 全券静态 |
