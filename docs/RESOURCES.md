# RESOURCES.md — 已有资源盘点

> **全部数字为本机当日只读取证（2026-10-21）**，引用前须现查。判据纪律：不采信库文档说法（一手取证纪律）。
> 上游分析正文：前期调研（内部文档，此处仅存结论）：S.md`。

---

## 1. 数据资产（本机通达信安装目录）

根：`D:\ProgramFiles\tdx`（**注意：不是 `D:\QMT`，那是券商 QMT 客户端，无 vipdoc**）

### 1.1 日线 `vipdoc\{sh,sz,bj}\lday`

| 市场 | 文件数 | 记录数 | 最早 | 最新 | 今日更新 |
|---|---|---|---|---|---|
| sh | 6,158 | 15,292,393 | 1990-12-19 | 2026-10-21 | 4,863 |
| sz | 5,918 | 14,156,365 | 1991-01-02 | 2026-10-21 | 4,511 |
| bj | 618 | 474,120 | 2020-07-27 | 2026-10-21 | 354 |
| **合计** | **12,694** | **≈29.9 M** | | | **9,728** |

体积 **913 MB**。文件大小 `= 记录数 × 32`（例：`sh600000.day` = 205,120 B / 6,410 条）。

### 1.2 分钟线

| 目录 | 文件数 | 体积 | 状态 |
|---|---|---|---|
| `fzline`（5 分钟 `.lc5`） | 9,483 | 2,909 MB | ⚠️ **整体冻结在 2026-08-31**（9,141 个里 9,060 个末条是 08-31，mtime 亦为 08-31 17:39） |
| `minline`（1 分钟 `.lc1`） | **0** | 0 | 从未有数据 |

⇒ **分钟线暂不可用**，登记 PENDING（需在通达信客户端端解决下载）。

### 1.3 财务 `vipdoc\cw`

**9,703 文件 / 2,549 MB**，命名 `gpbj430017.dat` / `gpsh600000.dat` 等。
格式：通达信财务数据专有格式（`pytdx.reader.HistoryFinancialReader` 可读）。
**未解析**，M6 阶段处理。

### 1.4 除权除息 `T0002\hq_cache\gbbq`

| 项 | 值 |
|---|---|
| 体积 | 5,944,714 B（5.9 MB） |
| 行数 | **204,990** |
| 覆盖代码 | **6,759** |
| 时间跨度 | **1990-03-01 .. 2026-10-21**（当日仍在更新） |
| 列 | `market, code, datetime, category, hongli_panqianliutong, peigujia_qianzongguben, songgu_qianzongguben, peigu_houzongguben` |
| `category` 分布 | 5→117,751 / 1→67,066 / 9→8,074 / 3→5,602 / 2→4,441 / 8→1,127 / 11→431 / 10→283 |

**与本地 lday 的覆盖关系**：本地 12,488 个代码中 **6,703 个（53.7%）** 有 gbbq 记录；
其余 5,785 个多为从未除权/新上市 ⇒ 对其「不复权 = 复权」成立。

### 1.5 板块数据 `T0002\hq_cache`

| 文件 | 体积 | 内容 |
|---|---|---|
| `block_gn.dat` | 759,896 B | 概念板块 |
| `block_fg.dat` | 450,466 B | 风格板块 |
| `block_zs.dat` | 326,694 B | 指数板块 |

另有 `base.dbf`（4.0 MB）/ `code2name.ini` 等代码名称映射。

---

## 2. 代码资产（可复用的解析实现）

**源码全部明文可读**，位于解释器 `site-packages/`。

### 2.1 三个库的真实关系（重要，勿按名字理解）

```
pytdx 1.72      ← 原始实现（rainx/pytdx）
   ↑ fork（同名同构）
tdxpy 0.2.7     ← pytdx 分支，修了科创板 68 段
   ↑ 硬依赖（Requires-Dist: tdxpy）
mootdx 0.11.7   ← 框架层，用 tdxpy 内核 + 自己的补丁类
```

**`eltdx` 1.0.2 是纯网络客户端，不读本地**（全包搜 `vipdoc`/`lday`/`fzline`/`T0002` 零命中）。

### 2.2 可直接复用的文件

| 文件 | 体积 | 用途 | 本项目怎么用 |
|---|---|---|---|
| `pytdx/reader/daily_bar_reader.py` | 4,954 B | 日线解析 + 系数表 | **照抄格式**，系数表自己重写 |
| `pytdx/reader/lc_min_bar_reader.py` | 3,015 B | 分钟线解析 + u16 日期 | 照抄日期解码 |
| `pytdx/reader/gbbq_reader.py` | 16,294 B | **除权表解析** | ⚠️ **只有 pytdx 有**，直接复用 |
| `pytdx/reader/history_financial_reader.py` | 1,059 B | 财务 `cw` | M6 复用 |
| `pytdx/reader/block_reader.py` | 4,876 B | 板块 `.dat` | M6 复用 |
| `pytdx/reader/base_reader.py` | 534 B | `unpack_records` 循环 | 三行即等价 |
| `mootdx/contrib/compat.py` | — | 代码段分类（覆盖最全） | 参考其 `get_security_type` |

### 2.3 ⚠️ 不能直接用的部分：系数表有错

三个库的 `SECURITY_COEFFICIENT` 对**深市可转债成交量**给 `raw × 0.01`，实测既非「张」也非「手」：

```
127047  2026-10-21
  raw_vol = 22,755（手，每手 10 张）   amount = 28,931,944 元
  amount / raw_vol = 1,271.45 元/手 = 127.1 元/张
  raw_close / 10000 = 126.89 元/张            ✅ 价格系数对
  raw_vol × 0.01    = 227.55                  ❌ 量纲无意义
```

且 `SH_BOND` 给 `×1.0`、`SZ_BOND` 给 `×0.01` —— **同一资产类别沪深两套口径**，三家都没修。

另外：`pytdx`/`tdxpy` 遇科创 ETF（58 段）**直接抛 `NotImplementedError`**（588230 实测）。

⇒ **结论：参考它们的格式，不照抄它们的系数。**

---

## 3. 环境资产

| 项 | 值 |
|---|---|
| 解释器 | `python`（3.13.5） |
| 已装 | numpy 2.2.6 / pandas 2.3.3 / **pyarrow 22.0.0** / pytest 7.4.0 / scipy 1.16.3 / sqlite3 |
| 未装 | duckdb（**本项目不用**） |
| 磁盘 | D 盘需容纳约 1–2 GB 产出（parquet + 报告） |

---

## 3.1 逆向工具链（2026-10-21 安装，全部在 D 盘）

> **安装原因**：C 盘仅剩 5.4 GB，D 盘 66.6 GB ⇒ 全部装 D。
> **后续会话必读**：这些工具**不在系统 PATH 的默认位置**，用前必须设环境变量。

| 组件 | 路径 | 版本 | 用途 |
|---|---|---|---|
| JDK（Temurin） | `D:\Tools\jdk21` | 21.0.12.1 LTS | Ghidra 必需（≥21） |
| Ghidra | `D:\Tools\ghidra` | 12.1.4 PUBLIC | 反编译 / 反汇编引擎 |
| rea | `npx rea-agents@latest` | 6.7.0 | 逆向 MCP/CLI 编排层 |

**用户级环境变量（已持久化）**：

```
JAVA_HOME          = D:\Tools\jdk21
GHIDRA_INSTALL_DIR = D:\Tools\ghidra
PATH              += D:\Tools\jdk21\bin
```

**新开 shell 若 `python`/`java` 找不到，先执行**：

```powershell
$env:JAVA_HOME="D:\Tools\jdk21"
$env:GHIDRA_INSTALL_DIR="D:\Tools\ghidra"
$env:PATH="D:\Tools\jdk21\bin;" + $env:PATH
```

**验证**：

```powershell
npx rea-agents@latest doctor
# 期望：ghidra / ghidra-platform / ghidra-architecture / ghidra-installation
#       / ghidra-version / ghidra-headless / ghidra-native_decompiler / ghidra-java
#       全部 classification: healthy
```

**实测可用**（2026-10-21）：

```powershell
npx rea-agents@latest analyze "D:\ProgramFiles\tdx\TCalc.dll"
#   → pe / x86 / sha256 13facaa5…02e7f5   ✅

npx rea-agents@latest search-bytes "D:\ProgramFiles\tdx\TCalc.dll" 5349474e414c535f55534552
#   → 命中 0x100f0aa8 (.rdata, file_offset 981672)  ✅
```

**已知限制**：

| 项 | 说明 |
|---|---|
| Hopper | **Windows 不支持**（macOS 独占），rea 报 `unsupported_host` |
| IDA | 需 `REA_IDA_MCP_CONFIG`，未配置 |
| Ghidra 数据库修改 | Windows 上不支持（`annotate-native-function` / `set-address-name` 不可用） |
| `search-bytes` | **只接受十六进制模式**，不接受字符串（要用 ASCII 转 hex） |
| `xrefs` 对帮助文本 | 返回空——帮助串不被代码直接引用，需从 API 调用点倒推 |

**反编译命令示例**（用于挖 `FINANCE` 的 ID 表等）：

```powershell
npx rea-agents@latest decompile "<path>" --address 0x<addr>
npx rea-agents@latest analyze-function "<path>" --address 0x<addr>
npx rea-agents@latest procedure-pseudo-code "<path>" --address 0x<addr>
```

> 若只需"字符串/字节级"分析（本项目多数场景够用），**不必依赖 Ghidra**：
> `scripts/probe_dll_exports.py` / `probe_dll_strings.py` / `probe_formula_table.py`
> 是纯 Python 自写实现，不依赖 JDK，跑得更快。

## 4. 上游可参考的分析与缺口文档

| 文件 | 内容 |
|---|---|
| 前期数据源调研 | 11 类数据面、8 项单源、16 起历史数据事故 |
| 前期三方库深度调研 | 三个库的源码级差异、系数表缺陷 |
| 前期工程事实库 | 数据面指针 |
| 工程纪律 | 只读、统一口径、一手取证 |
| 数据契约模板 | 参考模板 |

---

## 5. 已知不可用 / 待解决

| 项 | 状态 | 下一步 |
|---|---|---|
| 5 分钟线 | 冻结 2026-08-31 | 需在通达信客户端开「分钟数据下载」并观察是否恢复 |
| 1 分钟线 | 无数据 | 同上 |
| `vipdoc\cw` 财务格式 | 未解析 | M6 |
| 板块 `.dat` 格式 | 未解析 | M6 |
| 北交所 `bj` 目录 | 三个库**都不支持** | 自写时补 `bj` 分支 |
| 指数 `amount` 字段 | 不可信（399006 `3.99e11`，倍率 104） | 指数只用价格，不采信 amount |

---

## 6. 变更记录

| 日期 | 变更 |
|---|---|
| 2026-10-21 | 建立本文：数据资产四项、代码资产（含三个库关系与系数表缺陷）、环境、上游文档、待解决六项 |
