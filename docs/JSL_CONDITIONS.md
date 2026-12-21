# JSL_CONDITIONS.md — 集思录登录态条款数据：实测定案

> **背景**：miniqmt 禁用后，用户提出「jisilu 支持登录，既能获取历史数据也能持续积累增量」。
> 本轮用 `config.yaml` 现有 cookie 池（`convertible_bond.jisilu_cookies`，嵌套路径）实测全部端点。
> **时点**：2026-10-22

---

## 0. 结论

**方案靠谱，且比预期更好**：cookie 池现成、登录态有效、四个端点全部命中。
三项缺失数据的覆盖：

| 缺失项 | jisilu 能力 | 判定 |
|---|---|---|
| **is_call 强赎状态历史** | `redeem_list` 318 行全量，`force_redeem`/`redeem_flag` 字段即事件态；**历史变迁需从今日起逐日快照累积**（无全历史端点） | 🟡 增量 OK / 回溯需公告源 |
| **下修事件全量** | **`adj_logs?bond_id=` 单券调整记录**（股东大会日/下修前价/下修后价/生效日/下修底价）——**全历史**（113066 命中 2023-07-24 那次） | ✅ **完全解决** |
| **rating 变动** | `cb_list_new` 63 列含 `rating_cd` 当前态；历史变迁同样需逐日累积 | 🟡 同 is_call |
| （额外）退市券 738 只全清单 | `delisted`（含存续期最高/最低价、首末日） | ✅ 意外收获 |

---

## 1. 接入要点（实测踩坑）

### 1.1 cookie 提取

cookie 在 `config.yaml` 的 **`convertible_bond.jisilu_cookies[0]`**（嵌套在策略段下，
不在顶层）。提取方式：递归找含 `kbzw__user_login` 的字符串。现行 `JisiluClient`
的 cookie 池机制保留（多 cookie 轮换+失效切换），本文只验证连通性。

### 1.2 端点清单（全部 200）

| 端点 | 返回 | 内容 |
|---|---|---|
| `/data/cbnew/redeem_list/` | JSON 318 行 | `force_redeem/redeem_flag/redeem_price/redeem_dt/recount_dt/curr_iss_amt` —— 强赎回售全状态 |
| `/data/cbnew/adj_logs/?bond_id=` | **HTML 表**（非 JSON） | 股东大会日/下修前转股价/下修后转股价/**新转股价生效日期**/下修底价 |
| `/data/cbnew/cb_list_new/`（POST） | JSON 63 列（分页 30 行/页） | 现价/溢价率/**dblow**/rating_cd/bond_value/**option_value**/双低排序全字段 |
| `/data/cbnew/delisted/` | JSON **738 行** | 退市券全量：`orig_iss_amt/curr_iss_amt/delist_dt/max_price/min_price/first_price` |

> ⚠️ `adj_logs` 返回 **HTML 表格不是 JSON**——需 `re.findall(r'<tr><td>(.*?)</td></tr>')` 解析。

### 1.3 cb_list_new 分页

登录态 POST 返回 30 行/页（`page=1`），978 只 ≈ 33 页。**带 cookie 的全量分页抓取
按每次 1.5 秒节流**，单次全量 ~50 秒，日频可行。

---

## 2. 三项缺失数据的最终方案

### 2.1 下修事件（✅ 完全解决，可回溯全历史）

```
GET /data/cbnew/adj_logs/?bond_id={code}  → HTML 表解析
字段：股东大会日 / 下修前 / 下修后 / 生效日 / 下修底价
```

**集成点**：`build_cb_conditions.py` 的 conv_price 合成器，把 adj_logs 作为
**第二锚点源**（与 cb_share 的 convert_price 锚点合并），下修跳变不再依赖
"机械重建解释不了"的间接推断。

### 2.2 is_call 强赎状态（🟡 增量积累 + 现状快照）

- **当前态**：`redeem_list` 的 `force_redeem`（触发进度）/`redeem_flag`（公告状态）——
  比面板现有 `is_call` 四态映射更细（含 `redeem_remain_days/recount_dt`）
- **历史**：无回溯端点 ⇒ **从今日起每日快照落库**（16:00 后抓一次，追加进
  `cb_conditions.parquet`），半年后即成完整变迁史
- 补充回溯：`delisted` 的 `delist_notes` 字段含退市原因文本（含强赎退市记录）

### 2.3 rating 变动（🟡 同上，当前态 + 增量）

- 当前态：`cb_list_new.rating_cd` 每日快照
- 变动检测：逐日快照 diff（评级下调是转债因子的重要事件，快照 diff 足够）

### 2.4 意外收获：退市券 738 只

`delisted` 直接给出**面板缺失的退市券全清单**（含存续期最高/最低价）——
这把上一轮"本地 TDX 独有的 214 只退市券"补齐了名称与生命周期元数据。

---

## 3. 合成器升级路径（build_cb_conditions.py v2）

```python
# v2 锚点源（优先级从高到低）：
#   1. jisilu adj_logs  下修事件（公告价，全历史）
#   2. cb_share 锚点    转股公告当期价（日频密度）
#   3. gbbq 机械重建    正股除权被动调整（无公告时兜底）
# 合成逻辑：事件时间轴合并三源 → 逐日 forward-fill → 与面板真值 diff 报警
```

现状（v1）三券已全对；v2 加 adj_logs 后可把"静默券"的下修覆盖从
"依赖 cb_share 锚点密度"提升到"全历史公告级"。

---

## 4. 纪律

- 抓取节流 ≥1.5s/请求，UA/Referer 固定，**失败退避不重试轰炸**
- cookie 失效处理：wall 检测（"请登录"）→ 切换 cookie 池 → 全失效告警（沿用现有机制）
- 数据落库分层：**原始快照（不可变 append-only）→ 合成层（可重算）**——与
  统一数据口径一致

---

## 变更记录

| 日期 | 变更 |
|---|---|
| 2026-10-22 | 实测定案：cookie 池（嵌套路径）有效；四端点全通（redeem 318/cb_list 63 列/delisted 738/adj_logs HTML 表）；**下修事件全历史由 adj_logs 解决**；is_call/rating 定性为"现状有、历史自今日累积"；合成器 v2 升级路径确定 |
