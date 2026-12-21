# UNIFIED_API.md — 统一数据接口标准（唯一正文）

> **状态**：✅ v1 落地（2026-10-27）。入口 `src/tdxlocal/pro.py`：`from tdxlocal.pro import pro`。
> 本文件是**接口命名标准与能力总表**的唯一正文；接入方式见 `README「安装与环境」节`；
> 自动化见 `update.py` docstring 与 `UPDATE_PIPELINE.md`。

---

## 0. 一句话

通达信的**本地 vipdoc + 行情协议（7709/7727）+ 盘后报表（zhb.zip）**三条数据面，
收敛成一个 **tushare 形状**的统一门面：

```python
from tdxlocal.pro import pro            # 等价姿势：ts.pro_api()

pro.daily(ts_code="600000.SH", start_date="20261001")   # 离线 .day，零误差对拍
pro.stk_mins(ts_code="600000.SH", freq="5min")          # 在线协议分钟（实时新）
pro.realtime_quote(["600000", "000001"])                # 五档盘口
pro.hk_daily(ts_code="02318.HK")                        # 港股（ExHq 协议）
pro.daily_basic_tdx(ts_code="600519.SH")                # PE_TTM/股息率/52周…
pro.index_member("中证2000")                            # 大指数成分
```

## 1. 命名标准（三条规则）

1. **与 tushare 同目的接口同名**——tdx 标识在包名（`tdxlocal.pro`），方法名保持
   tushare 形状，换数据源零改码：`daily / fund_daily / cb_daily / index_daily /
   stk_mins / adj_factor / stock_basic / fund_basic / hk_daily / hk_basic /
   fund_nav / trade_cal / new_share / cyq_perf / cyq_chips / daily_basic`。
2. **tushare 没有的能力**按同风格（动词_名词）命名，可能与 tushare 语义混淆的
   加 `_tdx` 后缀：`realtime_quote / call_auction / f10 / xdxr / minute_data /
   transaction_data / dividend_tdx / daily_basic_tdx / index_member / spblock /
   block_index / hk_quote / hk_index_daily`。
3. **诚实原则**：本地/协议取不到的列**不出现**（同 `ts.daily_basic` 先例），
   绝不填 0 骗人；未标定口径显式注明（见 §4 单位表）。

## 2. 能力总表（pro 全接口 × 数据面 × 对拍状态）

### ① 行情日线（离线主源 = vipdoc .day，日更管线覆盖）

> **[2026-11-18 新增 `source`]** 日线有**两个数据面**，不是一个：
> `source="local"`（默认，只读 `.day`，每交易日 17:30~17:55 后才含当日）、
> `source="online"`（行情协议 7709，**收盘后即刻**有当日）、
> `source="auto"`（本地历史 + 在线补当日，本地已含当日时**零触网**）。
> 默认值 `local` ⇒ 既有调用方一行不改、行为零变化。
> 实测（2026-11-18）：43 只标的当日 bar 全有、连跑 5 轮全中、单只 0.05~0.25 秒，
> 与本地 `.day` 重叠区间**逐元零误差**（600036 3,199 行、159993 1,645 行、
> 513770 1,151 行，close/open/high/low 全等）。

| 方法 | tushare 对应 | 对拍 |
|---|---|---|
| `daily(ts_code, trade_date, start/end_date, source=)` | `pro.daily` | **9 列零误差**（含全市场按日形态） |
| `fund_daily / cb_daily(…, source=)` | 同名 | 全过（转债 amount÷10000 口径已锁） |
| `index_daily(…, source=)` | 同名 | 价格零误差（深市量额不输出） |
| `adj_factor` | 同名 | 形状精确；绝对刻度先归一 |
| `trade_cal` | 同名 | 5/5 零差集 |
| `stk_mins(freq='1min/5min/…')` | `pro.stk_mins` | 在线协议源；本地 fzline 兜底 |
| `dividend_tdx` | `pro.dividend`（grain 不同：除权日 vs 报告期） | gbbq 99.51% |
| `financials` | income/balancesheet 子集 | 148 字段对拍 100%（无 ann_date） |
| `cyq_perf / cyq_chips` | 同名（¥1000/年档） | 自算（CYQ.md 换手率闭环） |

**在线日线的已知差异**（如实标注，勿当 tushare 完全等价）：

| # | 差异 | 影响 | 处置 |
|---|---|---|---|
| 1 | `pre_close` 取上一根在线 K 线收盘，**不按 gbbq 调除权** | 除权日 `change/pct_chg` 与 tushare 差一个除权比例 | `source="auto"` 已修（衔接段按 gbbq 除权理论价重算）；纯 `online` 请自行判除权日 |
| 2 | 历史深度受协议翻页上限（单次 ≤800 根） | 一次调用只回 `count` 根 | 要长历史用 `local` 或 `auto` |
| 3 | 停牌标的当日无 bar | 该日不出行（不造零值） | 与 tushare 一致 |

### ② 实时/盘中（在线协议 7709，`net.py`）

| 方法 | 说明 | 实测锚点（2026-10-27） |
|---|---|---|
| `realtime_quote(codes)` | 五档×60 只/批 | 600000 9.82 与日K一致 |
| `call_auction(ts_code)` | 集合竞价 9:15-9:25 撮合明细（tushare 无；集合竞价数据独立收费档的免费替代） | 136 档出数 |
| `minute_data(ts_code, date)` | 当日/历史分时 | 240 条 |
| `transaction_data(ts_code, date)` | 当日/历史逐笔 | 100+ 条 |
| `f10(ts_code, section)` | F10 全文 {章节:文本} | 最新提示/公司概况/财务分析/股东研究 |
| `xdxr(ts_code)` | 除权事件（在线单股） | 88 事件 |
| `stk_mins(source='online')` | 协议分钟 K（1/5/15/30/60 分） | 与 .day 同源 |

### ③ 港股/基金（ExHq 扩展协议 7727，`exhq.py`/`hk.py`/`fundnav.py`）

| 方法 | tushare 对应 | 对拍 |
|---|---|---|
| `hk_daily` | `pro.hk_daily` | vs 生产库 90.6% 全中 + **争议日腾讯仲裁全胜**（§4） |
| `hk_basic` | `pro.hk_basic` | 协议全量扫描（月更缓存） |
| `hk_quote` | — | 五档 |
| `hk_index_daily` | `pro.index_daily`（HK） | 恒指族 |
| `fund_nav` | `pro.fund_nav` 子集 | 单位净值**当日快照**（历史需 tushare） |

### ④ zhb 盘后面（服务器报表 zhb.zip，`zhb.py`，update.py 日更）

| 方法 | tushare 对应 | 字段可信度 |
|---|---|---|
| `daily_basic_tdx` | `daily_basic` 增强版 | PE_TTM/涨跌幅/区间动量=精确级（injoyai 10 股核验）；股息率=通达信口径 |
| `index_member("中证2000")` | `index_weight/member` | 中证2000=2000 只整（成员数自证） |
| `spblock()` | — | 36 板块：沪深港通名单/跨市场ETF/融资融券… |
| `new_share()` | `new_share` | 申购日/发行价 |
| `block_index(ts_code)` | — | 个股→880/881 板块指数（免名称匹配） |

### ⑤ 通道件（非 tushare 形状，独立入口）

| 入口 | 方向 | 说明 |
|---|---|---|
| `tdxlocal.alerts.AlertReader` | 通达信→外部 | 条件预警文件读取（内容指纹差分）；客户端需配置「预警输出到文件」 |
| `tdxlocal.extern_feed.ExternFeed` | 外部→通达信 | 写 `extern_user.txt`（GBK/原子写/数据号管理），公式侧 `EXTERNVALUE(0,ID)` |
| `tdxlocal.update` | — | 增量更新 CLI（zhb/hk/hk_basic/gpcw） |

## 3. 与既有三层的关系（不推翻，只收敛）

| 层 | 入口 | 地位 |
|---|---|---|
| **pro.py（新）** | `pro = ProAPI()` | **统一门面**，推荐所有新代码从这里进 |
| ts.py | `TSReader` | tushare 兼容层（pro 委托它做离线日线族） |
| api.py | `TDXClient/open_tdx` | MarketDataPort 鸭子类型形状（`pro.offline`） |
| public.py | `reader()` | mootdx 形状（存量兼容） |

## 4. 单位与口径表（调用前必读）

| 接口 | 价格 | 量 | 额 | 备注 |
|---|---|---|---|---|
| `daily/fund/cb/index_daily`（local） | 元 | vol=手（tushare 同款） | 千元（tushare 同款） | 已对拍零误差 |
| `daily/fund/cb/index_daily`（online） | 元 | vol=手（同款，**按类别分档换算**） | 千元（同款） | 见下方在线单位表 |
| `stk_mins` | 元 | **股**（协议手×100） | 元 | 与 tushare stk_mins 同单位 |
| `realtime_quote` | 元 | 股（协议整数） | 元 | servertime=HHMMSS |
| `net.get_kline`（底层） | 元 | **与 .day raw 同单位**（股票股/ETF 份/转债手） | 元（三日与 .day 逐元一致） | 底层保留协议原生单位 |
| `hk_daily` | 港元 | **股**（协议万股×10000，精度≈万股） | 港元 | **未复权**（与生产 ah_h_daily 口径一致） |
| `fund_nav` | 元 | — | — | 单位净值快照；511 债券 ETF 返净值（勿当市价） |
| `daily_basic_tdx` | — | — | amount=元 | dv_ratio 通达信口径 |

**在线日线的单位换算表**（2026-11-18 实测锚定；底层 `net.get_kline` 返回
的是「与 .day raw 同单位」，**不是一律手**——旧注释写「K 线 vol = 手」已订正）：

| 资产 | 在线 vol 单位 | → tushare vol | 在线 amount | → tushare amount | 实测锚点 |
|---|---|---|---|---|---|
| 股票 | 股 | ÷100 | 元 | ÷1000 | 600000 65,527,092 ↔ 655,270.92 手 |
| ETF/LOF | 份 | ÷100 | 元 | ÷1000 | 159993 31,881,196 ↔ 318,811.96 手 |
| **可转债** | **手** | **÷1** | 元 | **÷10000** | 113066 53,403 ↔ 53,403 手 / 67,864,408 ↔ 6,786.4408 |
| 沪指数 | 1:1 | ÷1 | 元 | ÷1000 | 000001 423,934,848 ↔ 423,934,832（舍入） |
| 深指数 | — | `None`（口径不明，不造假） | — | `None` | 399001 比值随成分统计波动 |

**hk 对拍实录（2026-10-27）**：vs 生产 `ah_h_daily_raw`（210 只 × 20 日）
close 全中 90.62%；超差 585 行经**腾讯直连仲裁**（02768/00038/00187 三只
争议日逐日核对）**全部是我方正确、生产链腿坏**（9-28/29 小偏差 210 行 +
10-13/14 冻结 375 行）⇒ ExHq 协议腿可作生产 H 股纠错源。

## 5. 在线层设计要点（为什么可靠）

1. **自研线协议**（wire.py）：pytdx 1.72 的响应读取假设严格成帧，2026 年云化
   服务器插入非请求帧即错位（实测 41 台「能连、K线空」——台数以
   `src/tdxlocal/wire.py` 头注为权威，服务器清单随时间变动）。本层按 `b1cb7400`
   前缀同步 + **msgid 配对**（对齐 injoyai/tdx 2026-10 实测语义）。
2. **连接探活双门槛**：TCP 通 ≠ 数据通（tdxrs「空响应切服」教训），
   `connect()` 用 1 根沪指日K验证数据面。
3. **请求帧字节级复刻 pytdx 实测布局**（finance 的 `01 00` 前缀、minute 的
   u16 市场、逐笔的 start/count 序等——本会话逐命令实测修正 6 处）。
4. **服务器池**：标准 10 台（2026-10-27 实测可用 115.238.90.165 置首）+
   ExHq 9 台（116.205.143.214 实测可用）；池会腐烂，探活换台是常态。

## 6. 变更记录

| 日期 | 变更 |
|---|---|
| 2026-10-27 | v1：wire/net/exhq/zhb/hk/fundnav/alerts/extern_feed/cyq/pro/update 十模块落地；50 新单测；协议 vs .day 零误差；HK 双源对拍+仲裁；zhb.zip 47 文件数据面开通 |
