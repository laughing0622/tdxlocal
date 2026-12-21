# PUBLIC_API.md — 开源接口（仿 mootdx，只做增量增强）

> **状态**：✅ 已完成，232 个测试全绿（22 个专测本层）。
> **入口**：`src/tdxlocal/public.py` · **单测**：`tests/test_public.py`
> **实测时点**：2026-10-22

---

## 0. 一句话

```python
from tdxlocal import reader
r = reader()
r.daily("600000")        # 与 mootdx 同签名
r.financial("600000")    # mootdx 没有 ← 增量
```

---

## 1. 为什么要「仿 mootdx」而不是自己设计

[mootdx](https://github.com/mootdx/mootdx) 是通达信数据读取的**事实标准**。
自己另发明一套接口 = 用户迁移成本，且没人知道该怎么用。

**策略**：接口签名**照抄 mootdx**，只补它没做的能力。

---

## 2. 能力对照（诚实声明）

| 能力 | mootdx | 本库 | 说明 |
|---|---|---|---|
| `.daily()` 日线 | ✅ | ✅ **同签名** | |
| `.minute(suffix=)` 分钟 | ✅ | ✅ **同签名** | |
| `.fzline()` 分时 | ✅ | ✅ **同签名** | |
| `.block()` 概念板块 | ✅ | ✅ **同签名** | |
| `.block_new()` 三类板块 | ✅ | ✅ **同签名** | |
| **`.financial()` 财务** | ❌ | ✅ **增量** | `gpcw` 148 字段 |
| **`.adjust()` 复权** | ❌ | ✅ **增量** | `gbbq` 除权 |
| **`.names()` 名称** | ❌ | ✅ **增量** | 55,053 代码 |
| **`.industry()` 行业** | ❌ | ✅ **增量** | 通达信 111 + 申万 349 |
| **`.base()` 基础表** | ❌ | ✅ **增量** | 8,478 只 × 40 字段 |
| **`.fund_blocks()` 基金板块** | ❌ | ✅ **增量** | 38 个 |
| **`.bars()` 统一 bars** | ❌ | ✅ **增量** | 单位归一 |
| `.formula()` 公式包 | ❌ | 🔶 `NotSupported` | 格式已破，密钥不可得 |
| `.fund_detail()` 基金明细 | ❌ | 🔶 `NotSupported` | 确认加密 |
| `.foreign_financial()` 海外财务 | ❌ | 🔶 `NotSupported` | 确认加密 |

---

## 3. 两处与 mootdx 的**有意差异**

### 差异 1：返回 `list[dict]`，不是 `DataFrame`

**理由**：不强制 pandas 依赖。

```python
rows = r.daily("600000")          # list[dict]
from tdxlocal import to_data
df = to_data(rows)                # 需要时再转
```

### 差异 2：单位全量归一

| 量 | 单位 | 自检 |
|---|---|---|
| 价格 | 元 | 日线原始需除倍率；**分钟线已是元** |
| 成交量 | 股 | 可转债「手→张」已换算 |
| 成交额 | 元 | `.day` 里是千元，已×1000 |

**恒等式**：`amount / (volume × close) ≈ 1.0`，实测 `1.0006`。

---

## 4. ⚠️ 三处 mootdx 有坑的地方，本库已修

### 坑 1：沪基金段被误判为深市

mootdx 的市场判定曾漏 `50/52/53/55`，导致 `510300` 按深市取数**静默无数据**。

本库的 `get_stock_market`：

```
60/68/50/51/52/53/55/56/58/11/20/90 → sh
43/83/87/88/920                     → bj
其它                                 → sz
```

### 坑 2：分钟线价格倍率

分钟线的原始值**已经是元**（实测 `510300` raw `4.685`、`000001` raw `11.72`）。
若按日线倍率再除，ETF 会变成 `0.004685`（错 1000 倍）。

### 坑 3：`gbbq` 必须按代码筛选

`read_gbbq()` 返回**整个文件**（204,990 行 / 6,759 只），不是某一只的。
直接传给 `build_qfq` 会把别人的除权事件算进来。

---

## 5. 完整用法

```python
from tdxlocal import reader, to_data

r = reader()                             # 自动找安装目录
r = reader(tdxdir=r"D:\ProgramFiles\tdx")  # 显式指定

# ① 行情（mootdx 对齐）
r.daily("600000")                        # 6,410 行
r.minute("600000", suffix=5)             # 10,512 行
r.fzline("600000")                       # 同 5 分钟
r.daily()                                # → 可用代码列表

# ② 板块
r.block(group=True)                      # 264 个概念板块
r.block(symbol="600000")                 # 该股所属概念
r.block_new(group=True)                  # 525 个（概念+风格+指数）
r.fund_blocks()                          # 38 个基金板块

# ③ 增量增强
r.financial("600000", period="20260630") # 148 字段
r.periods()                              # 148 期
r.adjust("600000", kind="qfq")           # 前复权
r.names("600000")                        # '浦发银行'
r.names()                                # 54,554 个代码
r.industry("600000")                     # 'T1001'
r.industry("600000", source="sw")        # 'X500102'
r.base("600000")                         # 当期快照（元）
r.bars("600000", period="1d", count=60)  # 统一 bars
r.symbols("sh")                          # 6,158 个代码

# ④ 未解项（显式抛，不静默）
r.formula()          # NotSupported: .tn6 密钥不可得
r.fund_detail()      # NotSupported: fundhold 加密
```

---

## 6. 复用策略（不重造轮子）

PyPI 上已有三个通达信库（pytdx/tdxpy/mootdx），本库**只写它们缺的**：

| 库 | 用途 |
|---|---|
| `pytdx-1.72` | **直接复用**：`gbbq` 解密（`GbbqReader.hexdump_keys`） |
| `tdxpy-0.2.7` | 参考：`gbbq` 解析思路 |
| `mootdx-0.11.7` | **接口对齐对象** + 参考：reader 工厂、block 解析 |

本库新增的（它们都没有）：
- `gpcw` 财务解析 + 148 字段映射
- `gbbq` 复权因子 + `build_qfq/hfq`
- `.tnf` 名称/拼音
- `tdxhy.cfg` 行业
- `base.dbf` 基础表
- `jjblock.dat` 基金板块
- `block_*.dat` 完整解析（它们只做了部分）

---

## 7. 依赖

**核心零依赖**（纯标准库）。可选：

```bash
pip install pandas      # 仅当要用 to_data()
```

---

## 8. 已知局限

| # | 局限 | 影响 |
|---|---|---|
| 1 | 无实时行情 | 需 QMT 桥或 eltdx |
| 2 | 分钟线可能冻结 | 依赖通达信客户端补数据 |
| 3 | `financials()` 全期约 20 秒 | 建议限定 `periods=` |
| 4 | 无 `ann_date` | PIT 受限 |
| 5 | 三个加密文件族未解 | 显式 `NotSupported` |

---

## 变更记录

| 日期 | 变更 |
|---|---|
| 2026-10-22 | 建立本文：仿 mootdx 接口（`reader()` / `StdReader`），5 个对齐方法 + 7 个增量方法 + 3 个 `NotSupported`；修 mootdx 三处坑（沪基金段/分钟倍率/gbbq 全量）；22 个单测 |
