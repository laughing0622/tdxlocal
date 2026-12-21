# UPDATE_PIPELINE.md — 增量数据自动更新管线（唯一正文）

> 正本 = `src/tdxlocal/update.py`（docstring 含全部细节）；本文是**调度与运维视角**。

---

## 0. 数据面分工（谁更新什么）

| 数据 | 更新者 | 时点 | 方式 |
|---|---|---|---|
| vipdoc 日线/财务/除权（.day/cw/gbbq） | **客户端盘后下载管线**（既有，不动） | 每交易日 17:30 | HTTP 三包（hsjday/tdxfin/tdxgp）下载解压 |
| **zhb 数据面**（板块指数/大指数成分/统计/资金流/新股） | **tdxlocal.update**（本管线） | 每交易日盘后 | 行情协议 0x06B9 拉 zhb.zip |
| **港股日线缓存**（AH 210 只+自选） | tdxlocal.update | 每交易日盘后 | ExHq 7727 增量 |
| 港股代码表 | tdxlocal.update | 每月 1 日 | ExHq 全量扫描（~2 分钟） |
| 财务按期文件（兜底源） | tdxlocal.update gpcw | 手动 | 协议 tdxfin/ 分片 |

**原则**：客户端盘后三包已覆盖的不重复建设；本管线只补三包不含的（zhb/港股/协议面）。

## 1. CLI

```powershell
python -m tdxlocal.update daily      # zhb + hk（幂等）
python -m tdxlocal.update zhb hk --force
python -m tdxlocal.update hk --extra-hk 09607,09927
python -m tdxlocal.update hk_basic   # 月更
```

## 2. 状态水位与守卫

- `data/update_state.json`：{dataset: {last_success, size/rows, …}}。
- **幂等**：当日已成功跳过；zhb 服务器 size 未变跳过。
- **失败不落水位**（下轮自动重试）；FAIL 前缀使 CLI 退码 1（可被调度器捕获）。
- **守卫看内容不看 mtime**（工程经验 教训）：zhb=服务器 size，
  hk=行数+交易日覆盖。

## 3. 挂接调度（二选一）

**甲（推荐）：并入外部调度**——调度脚本盘后链加：

```python
from tdxlocal.update import run_daily
results = run_daily()          # {dataset: 'ok ...' / 'FAIL: ...'}
```

随下次调度进程重启窗口生效；失败告警走既有通道。

**乙：独立计划任务**（需管理员授权注册）：

```powershell
schtasks /Create /TN tdx_local_update ^
  /TR "python -m tdxlocal.update daily" ^
  /SC DAILY /ST 18:05 /F
```

（E1 纪律：不依赖交互窗口；`python -m` 直跑无控制台弹窗需求。）

## 4. 产出物清单

| 文件 | 内容 | 消费者 |
|---|---|---|
| `data/zhb/`（47 文件） | tdxstat/stat2/spblock/tdxzs/tdxbk/tdxbjmore/xgsg… | pro.daily_basic_tdx / index_member / … |
| `data/hk/hk_daily.parquet` | AH 210 只 × ~30 日（tushare hk_daily 列） | 下游数仓 / AH 对拍 |
| `data/hk/hk_basic.json` | 港股主板代码表 | 月度 |
| `data/update_state.json` | 水位 | 运维/守卫 |

## 5. 已知边界

1. **zhb 依赖行情服务器**：协议池若整体腐烂（参考 2026 年多次），zhb 停更——
   守卫会暴露（last_success 不前进而非静默旧数据）。HTTP 面是否补 zhb.zip
   直链待验证（data.tdx.com.cn/vipdoc/zhb.zip 实测 404）。
2. **hk vol 精度 ≈ 万股**（协议口径），量敏感策略注意。
3. **hk_basic 全量扫描 ~1100 页请求**，只在月更跑；盘中勿跑（限流礼貌）。
4. ExHq 服务器列表会腐烂；update 失败首查 `smoke_net.py` 第 ③ 段。
