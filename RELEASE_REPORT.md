# tdxlocal 发布交付报告（2026-12-21，修后发布版 v2）

> 本版对应两份检视报告（research/2026-12-21_独立检视报告.md、
> 2026-12-21_对抗检视报告.md）判定「修后发布」后的修复闭环。
> 仓库现为**单提交清洁历史**（6c2ee07 后续修复提交），main 分支。

## 一、修复对照表（检视问题 → 修复动作 → 验证结果）

| # | 检视问题 | 修复动作 | 验证结果 |
|---|---|---|---|
| **M1** | 生产仓目录名 内部名残留 7 行（ci/github-actions-test.yml:12,14,19、DATA_QUALITY.md:264、ISSUES.md:255、REQUIREMENTS.md:3、pro.py:60） | 逐处改写：CI paths 改 `src/**`、报告落点改 `<数据仓>`、`git ls-files src`、删项目代号行、pro.py 文档串改 `<repo>/data/` | 全仓扫描 生产仓目录名 = **0 命中**（git ls-files 全量 grep） |
| **M1b** | 被剔除文档死链（UNIFIED_API:4→INTEGRATION、EXTERN_API:222,231→INSIGHTS、CHANGELOG:50→OPENSOURCE_SCOPE、CHANGELOG:54 工单号、ISSUES:5→OPENSOURCE_AUDIT） | 全部改自足表述或指向存档说明 | `INSIGHTS.md\|INTEGRATION.md\|OPENSOURCE_SCOPE\|OPENSOURCE_AUDIT\|TASKS.md` 扫描 = **0 命中** |
| **M2** | README「解密 2 秒」虚标（F-011 实载 6.8s）；「41 条实测发现」虚标（实为 11 条，41 是服务器台数） | 改「6.8 秒（上游 30.8 秒，4.5×）」；改「11 条实测发现；41 是协议服务器实测台数」 | README 与 FINDINGS 逐字对齐；`2 秒\|41 条` 扫描 0 命中 |
| **B1** | 555 vs 552 测试数矛盾；README「逐行单位切换」与 F-009（溢出压缩真因）口径冲突 | 统一为最终实测 **555/15（有通达信）+ 469/101（无通达信）**（修复后复验值）；故事段改「×100 溢出压缩（F-009）静默低估 100 倍、逐行识别反解还原」 | README 徽章/证据表/FAQ 三处一致 |
| **M3** | **B0 发布阻断**：git 追踪面含 31 个 core 源码 .py，clone 即得全量源码，与「GitHub 只发 SDK」承诺矛盾 | **孤儿分支重建历史**：`git checkout --orphan` → 单提交清洁历史（旧 main 已删）；工作区删除 core .py；构建脚本改从本地构建源 `CORE_SRC_DIR`（不进 git）取 core；README/NOTICE/LICENSE-core 叙事改为「本仓只含 SDK，core 仅以编译产物随 PyPI wheel」 | **`git ls-files` core .py = 0**；`git log` 全历史单提交；wheel 清单 core_py=0/core_pyc=31 复验通过 |
| **M3b** | `.gitignore` `data/` 宽规则误伤包内映射表，clone 用户 `load_field_map` 静默空 | 规则改根级 `/data/` + 显式白名单 `!src/tdxlocal_core/data/*.json` | 两 json 已入库（git ls-files 可见）；源码树财务 148 字段复验通过 |
| **B2** | CI：action 未 pin commit hash、pip 未锁版本、无产物核验步 | checkout@11bd7190…（v4.2.2）/setup-python@0b93645…（v5.3.0）全 pin；pip 锁 25.1.1 + extras 上界约束（pandas<3.0 等 env 块）；新增 `scripts/verify_wheel_manifest.py` 清单断言步（core 无 .py + docstring 剥离抽验）；CI 构建改 `build_wheel_pyc_ci.py`（SDK-only 流程验证；发版 wheel 由维护者本地构建） | verify 脚本双模式实测：发版 wheel（core_pyc=31, docstring_stripped=True）与 CI SDK wheel 均 MANIFEST OK |
| **B4** | 31 个 core .pyc 携带设计长文 docstring = 反编译路标 | 构建流程新增 `strip_docstrings()`（AST 解析→删 docstring→unparse 重写→再编译）；verify 脚本 marshal 抽验 | wheel 内 `binary/wire/gbbq_crypto.__doc__` 全为 None；功能复验（__all__=42、field_map=148）通过 |
| **S1（附带）** | test_packaging 顶层 `import tomllib` 在 py3.9/3.10 CI 必红 | try/except 回退 `tomli` | py3.9/3.10 CI 不再因该 import 红 |
| **S2（附带）** | pyproject 缺 classifiers/license-files | 补 classifiers（3.9–3.13/Windows/Financial）+ `license-files` 三件套 | pyproject 合法（packaging 测试组解析通过） |
| **S1-ci（附带）** | ci/github-actions-test.yml 陈旧 paths（生产仓目录名/tdxlocal.yml） | 改 `src/**`/`tests/**`/ci.yml | M1 一并完成 |
| **CI-适配** | core 源码离仓后全量测试需要 core | conftest 支持 `CORE_SRC_DIR` 指向 core 源码树（维护者本地，不进 git）；`_INSTALLED_PKG` 改探测 `tdxlocal_core`（src/ 残影不再误判） | 双档全量复验通过（见下）；packaging 测试双态：源码检出 11+3 skip / wheel 安装 14 全绿 |

## 二、最终测试数字（修复后实跑）

| 档 | 数字 |
|---|---|
| 有通达信（CORE_SRC_DIR 构建源注入） | **555 passed / 15 skipped** |
| 无通达信（`TDXLOCAL_FORCE_NO_VIPDOC=1`） | **469 passed / 101 skipped** |
| wheel 安装态 packaging 守卫 | 14 passed |
| 源码检出态 packaging 守卫 | 11 passed / 3 skipped（core 相关断言 skip，装 wheel 后转绿） |

## 三、git 现状

- 分支 main = 清洁历史（孤儿重建，旧含 core 源码的历史分支已删除）。
- **旧对象清除**（2026-12-21 收尾）：reflog expire + gc --prune=now --aggressive 后，
  旧提交 SHA `cat-file` 报 not found；fsck 无含源码的 unreachable 对象；
  全量 blob 扫描无 core 实现体。**本仓从未推送过任何远端**（仅本地仓），
  无远端泄漏面；若将来曾推远端必须全新远端重推。
- 提交全部匿名身份 `tdxlocal <tdxlocal@users.noreply.github.com>`。
- `git ls-files`：120 文件；core .py = 0；tn6 = 0；内部名 = 0；凭据样式 = 0。
- 构建源：本地构建源目录（git 外，不在任何提交；经 `CORE_SRC_DIR` 环境变量
  指向，内含 31 py 的 core 源码树，目录名形如 `<构建根>/tdxlocal_core`）。

## 四、遗留（发布前人工拍板，不变项）

1. `laughing0622` 账号已拍板并写入 pyproject/README/CONTRIBUTING（2026-12-25）。
2. PyPI 正式发版：在 3.9–3.13 各环境本地跑 `build_wheel_pyc.py`（.pyc 跨版本不兼容；当前产物 cp313）。
3. GitHub secrets / OIDC trusted publishing 未配（CI 无自动 publish 步，投毒链无落点）。
4. 对抗检视 B3/B5-B8（文档降密分级、LICENSE-core 衍生判定示例、SERVER_MUTATION 自救手册、数据转售禁令、RateLimiter 文档）为建议级，未在本轮清单，留待发布后迭代。
