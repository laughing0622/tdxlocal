# Contributing to tdxlocal

感谢关注 tdxlocal！欢迎 issue 与 PR。

## 行为准则

- 对事不对人；技术分歧拿实测数据说话。
- 「每个数字可溯源」是本库的核心文化：给结论就给证据。
- 骚扰、人身攻击、垃圾广告零容忍。

## 提 Issue 之前

1. **先搜现有 issue**（含 closed），避免重复。
2. 用最新 wheel（`pip install -U tdxlocal`）复现。
3. 按模板填环境：Python 版本、操作系统、是否装有通达信客户端（`TDXHOME`）。

## Issue 分类

| 类型 | 模板要点 |
|---|---|
| **bug** | 复现步骤 + 完整 traceback + 期望/实际行为。协议类问题附服务端返回（脱敏）。 |
| **数据口径** | 本库输出 vs 权威源（tushare 等）的逐条对比，标明对齐口径（见 docs/VALIDATION.md）。 |
| **feature** | 说清场景与期望 API 形状；与 tushare/mootdx 同目的接口优先对齐现有命名。 |
| **question** | 先读 README FAQ 与 docs/；文档缺口本身也是有效 issue。 |

## 提 PR

1. Fork → 分支（`feat/xxx` 或 `fix/xxx`）→ 改动。
2. **测试必须全绿**：
   ```bash
   python -m pytest tests -q                          # 有通达信环境
   TDXLOCAL_FORCE_NO_VIPDOC=1 python -m pytest tests -q   # 无通达信环境
   ```
3. **改 SDK 树（src/tdxlocal）的纪律**：
   - 禁止绕过门面直连 `tdxlocal_core` 内部模块（AST 守卫测试会拦）；
   - 门面顶层不得新增第三方依赖（`python -S` 冷导入冒烟会拦）；
   - 新增顶层第三方 import 必须同步登记 pyproject extra + test_packaging 映射。
4. **改 CORE 树（src/tdxlocal_core）的纪律**：
   - 对外符号只经 `tdxlocal_core/__init__.py` 的冻结 `__all__`；
   - 位级/协议/解密行为的改动必须附实测证据（指纹/对拍数字）。
5. 新功能带测试；bug 修复先写失败测试再修（提交里说明）。
6. 文档同步：新增能力至少更新 docs/ 对应手册与 CHANGELOG.md。
7. 提交信息用英文或中文均可，格式 `type(scope): summary`（如 `fix(wire): ...`）。

## 本地开发安装

```bash
git clone https://github.com/laughing0622/tdxlocal.git
cd tdxlocal
pip install -e .          # 源码检出 = SDK-only；CORE 缺失时接口调用给自解释报错
pip install -e ".[all]"   # 带全部可选依赖
```

> 注意：源码检出不含 CORE 实现（见 README「架构」）。跑门面契约测试需要
> 装 wheel；纯 SDK 逻辑测试与守卫测试可直接跑。

## 发布（维护者）

```bash
python scripts/build_wheel_pyc.py      # 产出 dist/：.pyc-only wheel + SDK sdist
python scripts/build_wheel_pyc.py --check
```
