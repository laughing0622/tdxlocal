"""tests/conftest.py — 两件事。

## 1. 让 tests 能 import 到 src/tdxlocal（不安装包）

## 2. 模拟「这台机器没有通达信」

真实 vipdoc 的端到端用例用模块级 `HAS_REAL = (TDXHOME 环境变量或常见默认安装根)/vipdoc`
做门。开发机上它恒为 True，于是**没人知道换一台机器会发生什么**——
开源/CI 评审最需要这个答案，却最难在开发机上观察到。

设 `TDXLOCAL_FORCE_NO_VIPDOC=1` 时，本文件把通达信安装根下的
`is_dir()` / `is_file()` 一律置 False（只 patch 这一个根，不影响
`tests/fixtures/mini_vipdoc`），从而精确复现「陌生人的机器」：

    TDXLOCAL_FORCE_NO_VIPDOC=1 pytest tests -q

它是**观测开关**，不是降级开关：只影响真实数据探测，不改变被测逻辑。
"""
import os
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

# 本仓只含 SDK 源码：src/tdxlocal_core 仅剩 data/（无 .py）。跑全量测试需要
# 编译 core（wheel 安装态，或维护者本地构建源）。CORE_SRC_DIR 指向「以
# tdxlocal_core 为目录名」的 core 源码树（典型维护者布局：core_build/tdxlocal_core）。
# 注意：src/ 里的无 .py 残影目录会产生 namespace 包，必须排在真 core 之后
# （remove + append），否则遮蔽真包。
_CORE_ENV = os.environ.get("CORE_SRC_DIR", "").strip()
if not (SRC / "tdxlocal_core" / "__init__.py").is_file():
    _core_dir = None
    if _CORE_ENV and (Path(_CORE_ENV) / "__init__.py").is_file():
        # 构建脚本同款：CORE_SRC_DIR 直接指向含 __init__.py 的 core 源码目录
        _core_dir = Path(_CORE_ENV)
    elif _CORE_ENV and (Path(_CORE_ENV) / "tdxlocal_core" / "__init__.py").is_file():
        # 旧布局：指向「含 tdxlocal_core/ 的父目录」
        _core_dir = Path(_CORE_ENV) / "tdxlocal_core"
    if _core_dir is not None:
        if _core_dir.name == "tdxlocal_core":
            _core_parent = str(_core_dir.parent)
        else:
            # 目录名不是包名（如 tdxlocal_core_src）：在临时目录建一个名为
            # tdxlocal_core 的副本；同时挂 sys.path 与 PYTHONPATH（子进程也要能导入）。
            import atexit
            import shutil
            import tempfile
            _tmp = Path(tempfile.mkdtemp(prefix="tdxlocal_core_pkg_"))
            shutil.copytree(
                _core_dir, _tmp / "tdxlocal_core",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            atexit.register(shutil.rmtree, _tmp, True)
            _core_parent = str(_tmp)
        if _core_parent not in sys.path:
            sys.path.insert(0, _core_parent)
        _pp = os.environ.get("PYTHONPATH", "")
        if _core_parent not in _pp.split(os.pathsep):
            os.environ["PYTHONPATH"] = (
                _core_parent + (os.pathsep + _pp if _pp else ""))
    if str(SRC) in sys.path:
        sys.path.remove(str(SRC))
        sys.path.append(str(SRC))

_REAL_TDX_ROOT = (os.environ.get("TDXHOME", r"d:\programfiles\tdx")
                  .strip().lower() or r"d:\programfiles\tdx")
_FORCE_NO_VIPDOC = os.environ.get("TDXLOCAL_FORCE_NO_VIPDOC", "").strip() == "1"

if _FORCE_NO_VIPDOC:
    _orig_is_dir = Path.is_dir
    _orig_is_file = Path.is_file

    def _under_real_tdx(path: Path) -> bool:
        try:
            return str(path).lower().replace("/", "\\").startswith(_REAL_TDX_ROOT)
        except Exception:                                    # pragma: no cover
            return False

    def _is_dir(self):                                       # type: ignore[no-untyped-def]
        return False if _under_real_tdx(self) else _orig_is_dir(self)

    def _is_file(self):                                      # type: ignore[no-untyped-def]
        return False if _under_real_tdx(self) else _orig_is_file(self)

    Path.is_dir = _is_dir                                    # type: ignore[method-assign]
    Path.is_file = _is_file                                  # type: ignore[method-assign]

# ── O-04 的正确解：让「因缺真数据而跳过」可见 ──────────────────
# 原任务写的是"把 66 处 skipif 改成 fixture 兜底"，但那些用例测的是**真实数据的
# 数值锚点**（如某标的历史收盘价），换成合成 fixture 只会把测试测软。
# 使用者真正需要的是：**跑完知道哪些没验**，而不是数量上"零 skip"。
_MISSING_DATA_HINTS = ("本机无", "vipdoc", "无 base.dbf", "无 gbbq",
                       "无 needini", "无 tushare", "无 cookie", "本机无 data/zhb")


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """结束时列出"因为本机缺数据所以没验证"的用例。"""
    stats = terminalreporter.stats.get("skipped", [])
    if not stats:
        return
    missing = []
    for rep in stats:
        text = f"{getattr(rep, 'longrepr', '')} {getattr(rep, 'reason', '')}"
        if any(h in text for h in _MISSING_DATA_HINTS):
            missing.append(rep.nodeid)
    if not missing:
        return
    terminalreporter.write_sep(
        "-", f"真数据依赖：{len(missing)} 条**未验证**（本机缺数据 ≠ 通过）")
    for node in missing[:15]:
        terminalreporter.write_line(f"  · {node}")
    if len(missing) > 15:
        terminalreporter.write_line(f"  … 另有 {len(missing) - 15} 条")
