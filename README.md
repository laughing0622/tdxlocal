# tdxlocal

**通达信本地数据的高质量 Python 出口**：本地 `.day`/`.lc1`/`.lc5`/财务/除权解析 +
行情协议客户端 + tushare 兼容门面。离线零第三方依赖。

<p>
<a href="https://github.com/laughing0622/tdxlocal/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/laughing0622/tdxlocal/actions/workflows/ci.yml/badge.svg"></a>
<a href="LICENSE"><img alt="License: MIT (SDK)" src="https://img.shields.io/badge/license-MIT%20(SDK)--blue"></a>
<a href="LICENSE-core"><img alt="Core: proprietary" src="https://img.shields.io/badge/core-proprietary%20(free%20to%20use)-orange"></a>
<img alt="Python" src="https://img.shields.io/badge/python-3.9%20%7C%203.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue">
<img alt="Code style" src="https://img.shields.io/badge/code%20style-flake8%20(clean)-brightgreen">
<a href="tests/"><img alt="tests" src="https://img.shields.io/badge/tests-66%20passed%20%2B%2043%20skipped%20(public%20contract%20%2B%20golden%2C%20no%20TDX)-brightgreen"></a>
</p>

> **非官方声明**：本项目与通达信及其权利人无关联、未获官方认可。
> 通达信及相关文件格式、协议归其权利人所有。许可结构：门面层 MIT，
> 实现层（`tdxlocal_core`，随 wheel 编译分发）免费使用但禁止再分发（见 LICENSE-core）。

---

## 为什么写这个库：一个真实的失败案例

2026 年，我们用 pytdx 的行情客户端对 **41 台通达信行情服务器**（云化节点）
做全量连接测试。结果：

> **41 台全部"能连接、列表命令通、但 K 线/五档返回空"。**

根因：pytdx 的响应读取假设「严格请求-响应成帧」。而现在的行情服务器会在
会话中插入非请求对应的帧（心跳回包、推送）。一旦错位，pytdx 把别人的帧当
本次响应解析，静默产出空数据。这不是网络问题，是**协议实现问题**。

`tdxlocal` 的 `wire.py` 自研了 PREFIX_RESP 成帧层，逐帧匹配请求序号，
41 台服务器上 K 线/五档/集合竞价/F10 全部稳定返回。

本地文件读取同样如此：`.day` 的成交量字段在超大成交日存在 ×100
溢出压缩（实测定案 F-009），pytdx 用固定系数换算会**静默低估 100 倍**。
`tdxlocal` 逐行识别溢出压缩并反解还原（`volume.py`
detect_unit_switch），并与 tushare 对拍验证。

**这就是 tdxlocal 存在的理由：每一个「协议怎么解、字段什么单位」都用
实测对拍钉死，而不是靠社区口口相传的旧知识。**

## 30 秒快速开始

```bash
pip install py-tdxlocal            # wheel 内含编译 core；GitHub 源码检出只含 SDK
```

```python
from tdxlocal.pro import pro    # tushare 同款使用姿势

pro.daily(ts_code="600000.SH", start_date="20261001", end_date="20261027")
pro.adj_factor(ts_code="600000.SH")
pro.stk_mins(ts_code="600000.SH", freq="5min", count=240)   # 在线协议分钟（实时新）
pro.hk_daily(ts_code="02318.HK")                             # 港股（ExHq 7727）
pro.daily_basic_tdx(ts_code="600519.SH")                     # 全市场 PE/股息率（zhb）
```

mootdx 兼容姿势：

```python
from tdxlocal import reader

r = reader()                                  # 自动找通达信安装目录（TDXHOME 环境变量）
r.daily("600000")                             # list[dict]，价元/量股/额元
r.financial("600000", period="20260630")      # gpcw 148 字段（全生态唯一已定名）
r.adjust("600000", kind="qfq")                # 前复权
r.names()                                     # 55,053 代码→名称全量
```

## 特性表

| 能力 | tdxlocal | pytdx | mootdx | 说明 |
|---|---|---|---|---|
| 日线/分钟线本地读 | ✅ | ✅ | ✅ | 单位归一：价元/量股/额元 |
| 财务 `gpcw` 148 字段定名 | ✅ | ❌ | ❌ | 独立交叉验证（≥2/6 样本一致才收） |
| 除权复权（本地 gbbq） | ✅ | ⚠️ | ❌ | 全文件 204,990 条，索引缓存加速 |
| 行业/板块/自定义板块 | ✅ | ❌ | ⚠️ | 含 7 位码 `.blk` |
| 代码名称表 | ✅ | ❌ | ❌ | 55,053 全量 + 拼音 |
| 协议成帧 | ✅ 自研 | ❌ 严格成帧 | ✅ | 41 台服务器实测全通 |
| 港股（协议级） | ✅ | ❌ | ❌ | 主板/创业板/指数 + 腾讯兜底 |
| 基金净值 | ✅ | ❌ | ❌ | ExHq 场外 |
| 筹码分布 | ✅ 自算 | ❌ | ❌ | |
| tushare 形状门面 | ✅ | ❌ | ❌ | 换数据源零改码 |
| 无通达信环境测试 | ✅ 公开侧 66+ | — | — | 黄金样本可重放 |
| 安装体积 | wheel ~1MB | — | — | 零第三方核心依赖 |

## 质量证据（每个数字可溯源）

| 证据 | 数字 | 出处 |
|---|---|---|
| tushare 对拍（股票/ETF 日线） | **偏差 0**（9 列逐日全等） | docs/FINDINGS.md F-007 |
| gbbq 解密全量指纹 | 205,484 条 × 8 字段 SHA-256 与上游实现一致 | docs/FINDINGS.md F-011 |
| 解密性能 | 同数据 6.8 秒（上游 30.8 秒，4.5×），纯标准库 | docs/FINDINGS.md F-011 |
| 交易日历 | 与 tushare `trade_cal` 5/5 零差集 | docs/UNIFIED_API.md |
| 换手率锚点 | 000001.SZ @ 2026-11-06 = 0.8453% 逐位一致 | tests/test_breadth_tdx_iface.py |
| 测试规模 | 有 core：66 passed / 43 skipped（无通达信档，`TDXLOCAL_FORCE_NO_VIPDOC=1`）；无 core：43 passed / 44 skipped（golden 跳过） | 公开仓实测（CI 为无通达信档） |
| 黄金样本 | 合成字节 fixtures，任何人 clone 可重放（sha256 锁定） | tests/test_golden_fixtures.py |
| 接口审计 | 256 个公开接口逐个实测归类 | docs/DATA_INTERFACE_AUDIT.md |

完整实测台账见 [docs/FINDINGS.md](docs/FINDINGS.md)（11 条实测发现；41 是协议服务器实测台数）与
[docs/ISSUES.md](docs/ISSUES.md)（问题台账）——我们把失败记录一并公开，
这是「这个库可信」的证据。

## 架构：SDK / CORE 分层

```text
┌─────────────────────────────────────────────────┐
│  你的代码                                        │
│    from tdxlocal.pro import pro                  │
├─────────────────────────────────────────────────┤
│  SDK 层（src/tdxlocal，MIT，源码可见）           │
│    pro.py     tushare 形状门面（33 接口）        │
│    public.py  mootdx 形状门面                    │
│    api.py     本地读门面（TDXClient/open_tdx）   │
│    units/quality/volume/checker/pool…           │  ← 质量自证层（公开）
├─────────────────────────────────────────────────┤
│  门面闸门（_coregate，lazy import）              │
├─────────────────────────────────────────────────┤
│  CORE 层（src/tdxlocal_core，随 wheel 编译分发）│
│    binary/wire    位级解析 · 协议成帧            │
│    net/exhq       7709/7727 行情协议            │
│    gbbq(+crypto)  除权解密内核                   │
│    ts             tushare 形状实现               │
│    update/zhb/hk  更新编排 · 板块 · 港股         │
├─────────────────────────────────────────────────┤
│  通达信客户端文件（vipdoc / T0002）· 行情服务器  │
└─────────────────────────────────────────────────┘
```

- **发布形态**：本仓（GitHub）只含 SDK 源码；CORE 实现源码不随仓分发，
  仅以编译产物（.pyc，发版时剥 docstring）随 PyPI wheel 分发，不发 sdist。
  从 GitHub 源码装的人拿到 SDK-only + 自解释报错（提示 `pip install py-tdxlocal`）。
- **冷导入纪律**：`import tdxlocal.pro` 零副作用、不触 core、不触 pandas
  （`python -S` 断言）；首次调用接口才加载 core。
- **边界守卫**：AST 测试扫描 SDK 树，禁止绕过门面直连 CORE 模块；
  CORE 对外符号 `__all__` 冻结。

## 安装与环境

| 需求 | 说明 |
|---|---|
| Python | 3.9–3.13 |
| 核心依赖 | **零**（离线路径纯标准库） |
| 可选 extra | `df`（pandas/NumPy）、`net`（requests）、`jsl`（集思录）、`tushare`（对拍）、`all` |
| 通达信客户端 | 本地读需要；`TDXHOME` 环境变量指向安装根（默认探测 `D:\ProgramFiles\tdx` 等常见位置） |

环境变量：

| 变量 | 作用 |
|---|---|
| `TDXHOME` | 通达信安装根（vipdoc/T0002 所在目录） |
| `TDXLOCAL_DATA_DIR` | 运行时缓存目录（zhb/gbbq 索引等） |
| `TDXLOCAL_JSL_CONFIG` | 集思录登录配置（自备 cookie，不入库不回显） |
| `TDXLOCAL_TUSHARE_TOKEN` | tushare 令牌（对拍用） |
| `TDXLOCAL_FORCE_NO_VIPDOC` | 设 1 时模拟「无通达信」环境（观测开关） |

## 示例

见 [examples/](examples/)：
[本地日线读取](examples/local_daily.py) ·
[在线行情协议](examples/online_quotes.py) ·
[港股日线](examples/hk_daily.py)。

## 文档

| 文档 | 内容 |
|---|---|
| docs/PUBLIC_API.md | 公开 API 速查 |
| docs/UNIFIED_API.md | tushare 形状门面唯一正文 |
| docs/DATA_QUALITY.md | 质量自证（q1–q7 恒等式） |
| docs/UPDATE_PIPELINE.md | 日更管线（zhb/港股/财务） |
| docs/CAPABILITY_MATRIX.md | 256 接口能力矩阵（与 pytdx/mootdx 对照） |
| docs/FINDINGS.md | 11 条实测发现（失败也记录；含 41 台服务器实测） |
| docs/ISSUES.md | 问题台账 |
| docs/VALIDATION.md | 对拍方法与口径 |

## FAQ

**Q: 不装通达信客户端能用吗？**
本地文件读取不行（没有文件可读）；在线协议接口（`stk_mins`/`realtime_quote`/
港股等）可以，只连行情服务器。测试套件同样支持无通达信环境
（`TDXLOCAL_FORCE_NO_VIPDOC=1`，474+ 用例）。

**Q: 从 GitHub clone 源码装，为什么调用时报「tdxlocal core 未随当前环境安装」？**
设计如此：SDK 层源码可见（MIT），实现层只随 wheel 编译分发。
`pip install py-tdxlocal` 即可。报错是自解释的，不会是裸栈。

**Q: 为什么返回 `list[dict]` 而不是 DataFrame？**
核心零第三方依赖。需要 DataFrame 时 `from tdxlocal import to_data; to_data(rows)`。

**Q: 支持复权吗？**
支持。`pro.adj_factor()`（tushare 形状因子）、`r.adjust(kind="qfq"/"hfq")`。
注意：与 tushare 对拍时用不复权口径（双方天然对齐，见 docs/VALIDATION.md）。

**Q: 数据会不会写坏我的通达信？**
`tdxlocal` 对 vipdoc/T0002 **只读**；写盘只发生在自建的运行时缓存目录。

**Q: 商用可以吗？**
可以，免费。约束见 LICENSE-core：不再分发 CORE 本体、不用于爬取滥用。

## 使用条款摘要

1. 门面层（`tdxlocal`）MIT；实现层（`tdxlocal_core`）免费使用、禁止再分发、禁止爬取滥用；
2. 通达信客户端文件与行情服务归其权利人；本项目未获官方认可；
3. 数据源凭据（cookie/token）自备，本项目不收集、不回显；
4. 行情协议客户端不得用于大规模抓取或破坏服务质量的用途。

完整条款：[LICENSE](LICENSE) · [LICENSE-core](LICENSE-core) · [NOTICE](NOTICE)。

## Contributing

见 [CONTRIBUTING.md](CONTRIBUTING.md)。安全漏洞走 [SECURITY.md](SECURITY.md) 私密渠道。

## 变更日志

见 [CHANGELOG.md](CHANGELOG.md)。
