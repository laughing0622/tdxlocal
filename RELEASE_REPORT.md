# tdxlocal 发布交付报告（2026-12-21）

## S1 组装

- 全新仓 `D:\MoneyProject\tdxlocal_release\`，git init（main 分支），5 个提交。
- 匿名身份：`tdxlocal <tdxlocal@users.noreply.github.com>`（仅仓级 git config）。
- 排除项核验：`git ls-files` 无 vendor/、docs_private/、reports/、tmp/、data/（除包内映射表）、`通达信公式.tn6`、scripts/diag_*、真实凭据。
- 追踪面 148 文件：tests 44、docs 33、src/tdxlocal_core 31、src/tdxlocal 13、fixtures 8、examples 3、scripts 2（build 脚本 + cb_conditions）、其余元文件。

## S2 卫生整改（5 硬阻断 + 22 建议级全清）

- 硬阻断：jsl_conditions 硬编码路径→仅环境变量+相邻推导；test sys.path→相对推导；pyproject Homepage→`https://github.com/TODO-ACCOUNT/tdxlocal`（发布时替换）；`.tn6` 不携带；NOTICE 重写（gbbq_crypto 自带实现取代 vendor 描述 + 非官方声明）。
- 机器路径：`TDXHOME` 环境变量（alerts/extern_feed/api 默认根/conftest/build_cb_conditions/gbbq 对拍）；`python -m` 取代 python13 绝对路径。
- 内部引用清零：天枢/tianshu/research_hub/autopilot/工单号/SYSTEM_FACTS/docs_private 死链 → 全库扫描 0 命中（src/tests/docs/scripts）。
- `TIANSHU_TUSHARE_TOKEN` → `TDXLOCAL_TUSHARE_TOKEN`（保留 `TUSHARE_TOKEN` 通用名兼容）。
- INSIGHTS/INTEGRATION/TASKS/OPENSOURCE_SCOPE/OPENSOURCE_AUDIT 五个内部决策文档不进公开面。
- FINDINGS.md / ISSUES.md 保留（可信度证据；vendor 记述为脱钩叙事的历史事实，NOTICE 口径一致）。

## S3 拆包重构（单包双树）

- SDK 树 `src/tdxlocal/` 13 py（含 `_coregate` 闸门）；CORE 树 `src/tdxlocal_core/` 31 py（30 模块 + `__init__` 门面）+ data/ 2 个映射表。
- core 门面 `__all__` 冻结 42 符号（34 设计符号 + TDXClient 组 5 + fetch_hk_tencent + MARKET + __version__ 等核对后实存符号），无死符号断言。
- pro.py lazy：模块级 `__getattr__` 无，改 `_core()` 闸门 + 方法内解析；`_LazyPro` 先例保留。
- public.py/api.py：顶层 0 直连 core；api 经 `_coregate.core()` + `_core().<module>` 访问。
- update.py 反向边消除：`from .pro import ProAPI` → core 内部 `_DailySession`（hq/ex/close 同语义薄实现）；`open_tdx` 延迟导入。
- CORE 内部跨树 import（cyq/g4day/minute_bulk/panel/t0pool/ts → api/units/holidays）全部改 `tdxlocal.*` 正向依赖。
- test_packaging 三断言 + AST 守卫（SDK 禁 `from .{core}`）+ 冻结符号使用校验 + 双布局 skip 纪律。
- pyproject：packages 双树声明；Homepage 占位；pytdx extra 语义改为"测试对拍用"。

## S4 测试全绿

| 档 | 结果 |
|---|---|
| 有通达信 | **552 passed / 18 skipped**（最后一轮；此前 555+15，zsblock 缓存超期 3 条转 skip） |
| 无通达信（`TDXLOCAL_FORCE_NO_VIPDOC=1`） | **469 passed / 101 skipped** |
| 陌生人 venv（wheel 安装 + 拷 tests） | 20 passed / 14 skipped（packaging+crypto+jsl 子集） |

修复实录：test_writer/批导包 → core 命名空间；run_daily 五数据集（zsblock 加入）；gbbq 指纹基准随客户端日更增长 → 记录数不符显式 skip 留痕；在线对拍窗动态推导；中证2000 缺日更缓存显式 skip；wheel 安装态 `-S` 断言 skip 纪律（子进程屏蔽 site-packages 是预期）。

## S5 GitHub 页面

- README 公网版：41 台服务器全灭故事开篇、徽章组、30 秒快速开始、特性表（vs pytdx/mootdx）、质量证据表（对拍零误差/指纹 205,484/2s vs 30.8s/日历 5/5）、SDK/CORE 架构图、FAQ、使用条款摘要、非官方声明。
- LICENSE（MIT，tdxlocal contributors）+ LICENSE-core（免费使用/禁再分发/禁爬取滥用，双许可条款）+ NOTICE（第三方归属/数据边界/凭据纪律）。
- CONTRIBUTING.md（issue 规范/PR 纪律/发布流程）+ CHANGELOG.md（FINDINGS 时间线 + 0.2.0 变更）+ SECURITY.md（私密报告渠道 + 范围界定）。
- `.github/workflows/ci.yml`：py3.9–3.13 × 无通达信/有通达信双轨 + wheel 构建 .pyc-only 核验 job + 安装冒烟。
- examples/ 3 个全部实跑验证通过（本地日线/在线行情五档+分钟+集合竞价+xdxr/港股 02318+HSI）。
- docs/ 33 篇精选公开（含 FINDINGS/ISSUES 可信度证据）。

## S6 构建产物核验

- `dist/tdxlocal-0.2.0-py3-none-any.whl`：core_py_count=0、core_pyc_count=31（**无 .py 源码**，tag 后缀已剥离——legacy sourceless 布局实测必须 `<name>.pyc`）、sdk_py 13/13、包内 data json 2 个。
- `dist/tdxlocal-0.2.0.tar.gz`：tar 格式核验，**core 零泄漏**（纯 SDK + 元文件）。
- 构建脚本 `scripts/build_wheel_pyc.py`（--check 核验模式）。
- 陌生人 venv 实测：`pip install wheel` → import OK、`__all__`=42、field_map=148、pro lazy 正常、no-core 场景自解释报错（`pip install tdxlocal`）。

## 遗留问题（发布前需人工拍板/执行）

1. **Homepage 占位**：pyproject/README 徽章/CONTRIBUTING 里的 `TODO-ACCOUNT` 需替换为正式 GitHub 账号。
2. **多版本 wheel**：.pyc 跨 Python 小版本不兼容，正式发 PyPI 需在 3.9–3.13 各环境跑一次 `build_wheel_pyc.py`（当前只出了 cp313）。
3. **gh-pages / PyPI token / GitHub Actions secrets**：发布链路配置不在本仓范围。
4. **ci.yml fulldx 轨**：GitHub runner 装不了通达信客户端，有通达信档在 CI 上只能跑合成/协议源用例；552 全绿档依赖本机环境，已在本机实测背书。
5. **中证2000 指数成分测试**依赖 `data/zsblock` 日更缓存（生产链路产物），公开 CI 会显式 skip——属预期。
6. 生产源码树 `D:\stockproject\research_hub\tdx_local_data` 全程只读，未做任何修改。
