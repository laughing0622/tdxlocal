# DATA_INTERFACE_AUDIT.md — 数据接口分类与质量评估

> 审计时间：2026-10-28 · 方法：AST 枚举全量接口 + 真数据实调 + 测试覆盖统计 + 新鲜度实测
> 口径：仅统计**公开**接口（类中非 `_` 开头的方法 + 模块级非 `_` 函数），含门面包装层

---

## 0. 结论

**256 个公开接口，7 类数据面。质量断档不在数量，在两处：**

1. **在线协议层（63 个接口）只有解析函数有离线测试，命令层零单测**——连接、分页、半包、字段布局变更这些真正会坏的地方，没有任何自动化守门。
2. **本地读接口的 13 个核心方法全部绑在"本机有通达信"上**，陌生机器一条都不执行（本轮已用合成样本补了形态层，但数值锚点仍在）。

一句话定级：**离线数据面达生产可用（A 级），在线数据面只达研究可用（B/C 级），自证层（质量判据+门禁）是全项目最强的一块（S 级）。**

---

## 1. 盘点

| 数据面 | 接口数 | 主实现 | 数据来源 | 新鲜度（2026-10-28 实测） |
|---|---:|---|---|---|
| ① 解析内核 | 17 | `binary` `units` `volume` | 原始字节 | 不适用（纯函数） |
| ② 本地文件直读 | 82 | `api` `public` `ts` `adjust` `gbbq` `financial` `names` `blocks` `dbf` `funds` | `vipdoc/**` + `T0002/hq_cache` | 日线最后一条 **20261027**（T-1 ✅）；`fzline` 冻结 **20260831 15:00**（❌ 58 天）；`minline` **0 文件** |
| ③ 在线行情协议 | 63 | `net`(7709) `exhq`(7727) `wire` `hk` `fundnav` `cyq` `market_price` `hk_fallback` | TCP 直连 + 腾讯兜底 | 实时（连接即取） |
| ④ 盘后数据包 | 18 | `zhb` | 服务器下载 `zhb.zip` | 本地缓存 **1.6 h 前**更新 ✅ |
| ⑤ 外部登录态 | 6 | `jsl_conditions` `creds` | 集思录（需 cookie） | 依赖人工日更快照 |
| ⑥ 质量与编排 | 29 | `quality` `checker` `tushare_ref` `panel` `update` | 本地 + 对拍源 | `data/zhb` `data/hk` `data/gpcw` 均 1.6 h ✅ |
| ⑦ 门面与注入 | 41 | `pro`(33) `alerts` `extern_feed` | 上述各面 + 通达信写回 | 随下层 |
| **合计** | **256** | | | |

> `gpcw` 财务：148 期文件（19881231–20261231），**最后一期有数据的是 20260630**；`gpcw20261231.dat` 仅 20 字节空壳。

---

## 2. 等级定义与分布

| 级 | 判据 | 数量（估） | 代表接口 |
|---|---|---:|---|
| **S** | 离线可测 + 多源对拍 + 口径已声明 | ~35 | `q1–q5`、`checker.gate`、`binary.read_day_file`、`units.convert_day`、`volume.implied_volume`、`names.read_all_names` |
| **A** | 有实测锚点（对拍过），但测试绑真数据机器 | ~33 | `daily` `fund_daily` `cb_daily` `index_daily` `stock_basic` `financials` `daily_basic_tdx` `index_member` `new_share` `adjust.*` `cyq_*` |
| **B** | 形状确定、数值单源或部分验证；命令层无集成测试 | ~75 | 在线行情各命令、`zhb` 解析族、`jsl` 五个方法、`fund_nav`、`hk_quote` |
| **C** | 语义未全验 / 已知字段缺陷 / 零测试 | ~95 | `xdxr` 非分红类别、`f10`、`block_index`、`spblock`、`stk_mins`、`transaction_data`、`foreign_financial` |
| **禁** | L5 未解或已证伪 | 8 | `formula`(tn6 密钥)、`fund_detail`、`foreign_financial` 内容、`gp<mk><code>.dat` 语义 |

---

## 3. 逐面评估

### ① 解析内核（S）

- 覆盖：`read_day_file` / `read_min_file` / `probe_*` / `decode_minute_date` / 三档倍率 / 成交量反解
- 证据：全量 2,992 万条解析；9,725 只有成交标的倍率反解；本轮新增 6 个合成样本锁定字节与期望值
- 坑（已声明在文档里）：分钟线日期是**压缩 u16**（`(y-2004)*2048+m*100+d`），用日线的 YYYYMMDD 解会得 2026-08-87；分钟线价格**已是元**，不能再除倍率
- 测试：离线全覆盖（`test_binary` 7 处引用、`test_units` 5 处）

### ② 本地文件直读（A，但有单点硬伤）

| 子面 | 接口 | 验证锚点 | 已知边界 |
|---|---|---|---|
| 日线/ETF/转债 | `daily` `fund_daily` `cb_daily` | Q6 对拍 15 标的全 PASS，偏差 0.000000 | 排序**倒序**（同 tushare），而 `api.bars` 是升序 |
| 指数 | `index_daily` | 沪指 vol 1:1、amount ÷1000 可信 | **深市指数 amount 不可信**（比值 3.1–7.1 波动），接口返回原始值 |
| 复权 | `adj_factor` `adjust.build_qfq/hfq` | gbbq 2,450 事件 99.51% | **单标的 30–33 秒**（实测两次），见 §4-①；绝对刻度需按最新日归一 |
| 财务 | `financials` `periods` | 148 字段 / 108 期有数据 | **无 ann_date**（PIT 受限，AGENTS G2 直接禁入回测）；`list_periods` 暴露空壳期 |
| 基础表 | `base_row` | 21 字段数值对拍（15 个 7/7） | 单期快照、金额千元、17 字段未定名 |
| 元数据 | `stock_basic` `names` `blocks` `industries` `fund_blocks` | `.tnf` 与 tushare **5576/5576 = 100%** | 行业只有**代码**无名称（`X500102`）；板块成员 **400 上限截断**（32 个板块）；名称定长 16 字节可能截断 |
| 市场覆盖 | — | sh 6160 / sz 5922 / bj 371 个 `.day` | 北交所代码是 `81xxxx`/`82xxxx`，`classify` 里的 `43/83/87` 前缀在本地**无对应文件** |

### ③ 在线行情协议（B/C）

- 命令层接口 63 个（`net` 22 + `exhq` 17 + `hk` 6 + 其他），**零集成测试**
- 仅有的保护是 `parse_*` 合成响应体单测（10 个用例，覆盖 K 线/五档/列表/财务/除权/分时/逐笔/竞价），即"帧解析"可信、"命令编排"未验
- 已知陷阱（代码注释里已写）：握手通 ≠ 数据通（须日 K 探针验证）；`get_instrument_list_all` 约 1100 页请求（~2 分钟，只适合日更缓存）；五档 ≤60 只；逐笔每页 ≤1800/2000
- 单点风险：`stk_mins` 是**唯一**能取到当月分钟线的路径（本地 `fzline` 冻结、`minline` 不存在），却零测试

### ④ 盘后数据包（B）

- `zhb` 18 个接口：9 个 `parse_*`（cfg/dat 文本解析）+ `ZhbPack` 9 个查询
- 验证：`stat()` 有 1 个单测；`pe_ttm` 抽样合理（600519 → 20.81），但**无对拍锚点**
- 下载是原子的（先解临时目录再整体替换），缓存 1.6 h 前更新，日更链路在跑
- 坑：`stat2[13]` 是推断出的板块归属列（`block_index` 依赖它，无独立验证）

### ⑤ 外部登录态（B-）

- `jsl_conditions` 5 个方法；robots 全站禁抓，模块自我限速 ≥2 秒、只做单请求、不翻页、不伪造 UA
- cookie 现在走四级发现（本轮改造），无凭据即 `LoadError`，不降级
- 条款覆盖率：**约 40%**（`CB_REPRO`：日频项 `remain_size`/`conv_price` 历史无本地源）

### ⑥ 质量与编排（S）

- `q1`–`q5` + `checker` 三层门禁是全项目最扎实的部分：13/9/3/5/4/6 次测试引用，**全部离线可跑**
- 亮点判据：Q1 单位自洽（隐含倍数落在类别合法集）、Q1b 物理层倍率、Q5 复权恒等式（复权不许创造或消灭日内涨跌幅）
- 缺口：`Q4`/`Q6` 需外部数据，`Q6` 对拍结果不入库；`panel.market_panel` 零测试

### ⑦ 门面与注入（A/B 混合）

- `ProAPI` 33 个方法：**13 个有测试引用，且 100% 落在 `skipif(not HAS_REAL)` 内**；20 个零引用
- 零测试清单（按价值排序）：`stk_mins`、`realtime_quote`、`call_auction`、`transaction_data`、`f10`、`xdxr`、`hk_quote`、`hk_index_daily`、`block_index`、`spblock`、`index_member`、`fund_basic`、`dividend_tdx`、`cyq_chips`、`daily_basic_tdx`
- `alerts`/`extern_feed`（写回通达信）有离线往返测试 ✅

---

## 4. 本轮实测发现的六条缺陷（新证据）

| # | 缺陷 | 实测证据 | 影响 |
|---|---|---|---|
| ① | **`adj_factor` 单标的取 6 天要 30–33 秒**，两次调用无改善 | `call#1: 30.1s / call#2: 33.5s`，结果相同 | 复权是回测主路径，等于每次重算全表；`gbbq_cache` 索引未命中主路径 |
| ② | **`xdxr` 存在类别字段垃圾值** | `category=6`（2003-01-03）`panqianliutong=5.877e-39`（f32 未填位被当数值解） | 股本变迁类事件不可直接用；需按 category 白名单输出字段 |
| ③ | `trade_cal` 的 `pretrade_date` 恒为 `None` | 14 个交易日全 `None` | 形状兼容 tushare、值不兼容；下游做"前一交易日"计算会踩空 |
| ④ | `stock_basic.industry` 是通达信行业**代码**（`X500102`）而非中文名 | `head={'industry': 'X500102'}` | 与 tushare 同名接口语义不一致，迁移时静默变形 |
| ⑤ | `list_periods` 与 `financials` 口径不一致 | `list_periods` 给 148 期（含 20 字节空壳 20261231），`financials` 只给 108 期 | 调用方按 periods 遍历会拿到空期 |
| ⑥ | 排序约定分层不一致 | `pro.daily` 倒序（20261027 → 20261020），`api.bars` 升序 | 同一库两套约定，拼接/切片易错 |

另记：本轮把 `pro` 改为懒构造后，`type(pro)` 不再是 `ProAPI`（反射/`isinstance` 场景会受影响，正常调用不受影响）。

---

## 5. 测试覆盖真相（AST + 文本统计）

| 层 | 接口数 | 有测试引用 | 只在本机生效 | 零引用 |
|---|---:|---:|---:|---:|
| `ProAPI` | 33 | 13 | 13 | **20** |
| `StdReader` | 19 | 14 | 13 | 5（`tdxdir` `pinyin` 等） |
| `TSReader` | 10 | 9 | 9 | 1（`fund_basic`） |
| `TDXClient` | 14 | 11 | 11 | 3（`warmup` `days` `bars_adjusted`） |
| `HqClient` | 22 | 0（间接 3） | — | **22** |
| `ExHqClient` | 17 | 0（间接 3） | — | **17** |
| `ZhbPack` | 9 | 1 | 1 | 8 |
| `quality` | 7 | 7 | 0 | 0 |
| `checker` | 2 | 1 | 0 | 1 |

> "只在本机生效"= 用例被 `skipif(not HAS_REAL)` 包住；本轮已把 L0 从"收集失败"修到 277 passed / 74 skipped，但**数值锚点仍然只在有通达信的机器上守门**。

---

## 6. 优先修五个（按 收益/成本 排序）

| # | 动作 | 收益 | 成本 |
|---|---|---|---|
| 1 | `adj_factor` 走 `gbbq_cache` 且加一次调用耗时断言（<2s） | 复权从 30s 降到可用区间；顺手暴露缓存失效 | 半天 |
| 2 | 给 `HqClient`/`ExHqClient` 的命令层加"录制-回放"集成测试（录一次真实响应体入 fixture） | 一次性给 39 个接口上守门，CI 可跑 | 1 天 |
| 3 | `xdxr` 按 category 白名单输出字段 + 脏值断言（非有限/超小值即拒） | 消除静默错值（项目最怕的失效模式） | 2 小时 |
| 4 | `trade_cal.pretrade_date` 由日历自算填值 | 与 tushare 语义对齐，避免下游踩空 | 1 小时 |
| 5 | `list_periods` 过滤空壳期（或加 `require_data=True` 参数） | 两接口口径一致 | 半小时 |

---

## 7. 明确不可用清单（禁）

| 接口 | 原因 | 文档指针 |
|---|---|---|
| `StdReader.formula`（`.tn6`） | 格式已破（Blowfish-ECB 自测通过），**本样本密钥需用户密码派生，离线不可得** | （.tn6 逆向记录：私有文档）/ TN6_FORMAT.md` |
| `StdReader.fund_detail` | 8B 分组 ECB，密钥未知 | `FUNDS.md` §2 |
| `StdReader.foreign_financial` | 已证伪"与 gpcw 同构"（16B 重复率 2.6–7%，疑 CBC） | `FINDINGS.md` F-006 |
| `cw/gp<mk><code>.dat` | 语义已证伪（6 项检验全否） | `FINANCE_IDS.md` §3 |
| `cw/*.dat` 的 `flag=13` | 语义未解，不再投入 | `FINDINGS.md` F-007 |
| `signals_user_*` 的值 | 格式已解、**值语义未解**，仅可作离线样本 | （逆向记录：私有文档） |

---

## 8. 一句话给下游

> 要回测：只用 ② 的日线/复权/财务（财务须自行补公告日），别碰 `adj_factor` 的绝对刻度与深市指数 amount。
> 要实盘信号：③ 的分钟与五档是唯一路径，但它**没有集成测试**，上生产前必须自己录一段响应体做回放验证。
> 要引用结论：⑥ 的 `quality`/`checker` 可以直接当"数据可用性证明"用。
