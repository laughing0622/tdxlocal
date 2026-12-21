# Changelog

本文件按时间线记录用户可见的变化。日期为事实发生/定案日期。

## [0.2.0] — 2026-12-21（公开发布基线）

### Added
- 单包双树发布形态：SDK（`tdxlocal`，MIT，源码可见）+ CORE
  （`tdxlocal_core`，随 wheel 以编译产物 .pyc 分发）。
- 门面懒加载：`import tdxlocal.pro` 零副作用（不触 core、不触 pandas）；
  源码检出环境调用接口时抛自解释 ImportError（提示 `pip install tdxlocal`）。
- 拆包守卫测试三断言：无 core 冷导入成功 / 调用报错自解释 /
  SDK 模块 `python -S` 全量可导入；AST 扫描禁止 SDK 树绕过门面。
- CORE 门面 `__all__` 冻结（42 符号），无死符号断言。
- pyproject 双许可：SDK MIT + CORE 专有（LICENSE-core）。
- GitHub CI：py3.9–3.13 × 有/无通达信双轨矩阵。

### Changed
- `update.py` 不再反向依赖 SDK 门面（CORE→SDK 循环边消除），
  日更连接下沉为 core 内部 `_DailySession`。
- 机器路径参数化：`TDXHOME`（通达信安装根）、`TDXLOCAL_CB_PANEL`（对账面板）、
  `TDXLOCAL_JSL_CONFIG`（集思录配置）；全部硬编码项目路径清除。
- tushare 令牌环境变量改名 `TIANSHU_TUSHARE_TOKEN` → `TDXLOCAL_TUSHARE_TOKEN`
  （旧名仍兼容读取顺序中的 `TUSHARE_TOKEN`）。
- `financial.load_field_map` / `dbf.load_field_map` 改为优先读包内映射表
  （随 wheel 分发），源码树回退 `<repo>/data/`。
- 财务/基础表映射表（`gpcw_field_map.json` / `basedbf_field_map.json`）
  作为独立验证成果随包分发。

### Fixed
- gbbq 解密对拍基准随本地 gbbq 文件日更增长会失配——改为记录数不符时
  显式 skip 并说明原因（fail-open 留痕）。
- 在线对拍窗口按本地最新交易日动态推导（硬编码窗口会随日更漂移变假红）。
- 缺 `data/zsblock` 日更缓存时中证2000 成分回落客户端指数板块（400 上限），
  测试显式 skip 说明而不是假红。

### Security / Hygiene
- 清除全部内部项目路径、内部系统名、内部工单号、内部文档引用
  （5 硬阻断 + 22 建议级，见开源卫生审计 2026-12-21）。
- `通达信公式.tn6`（用户私有资产）不进公开仓；全新 git 历史不携带。

---

### 历史里程碑（0.1.x 期间，摘自 docs/FINDINGS.md 时间线）

- 2026-10-21：立项。确立「数据检验以 tushare 为准」对拍纪律。
- 2026-10-26：单位归一定案（价元/量股/额元）；市场面板/实时价分工实测定案。
- 2026-10-27：港股协议级接入（ExHq 7727）。
- 2026-10-28：gbbq 解密自带化（脱钩第三方源码，全量指纹 205,484 条一致；
  性能 30.8s → 2s）；开源边界三层定稿（开源边界定稿（2026-10-28））。
- 2026-10-30：update 失败明细上结果行（可观测性修正）。
- 2026-11-06：换手率 4 位小数全同回归锚（000001.SZ）。
- 2026-11-09：指数成分双源（客户端板块 + zhb 盘后包）；宽度接口补全。
- 2026-12-04：AH 比价镜像回归钉（AH 比价镜像回归钉）。
- 2026-12-21：拆包设计 + 开源卫生审计定稿；公开仓组装。
