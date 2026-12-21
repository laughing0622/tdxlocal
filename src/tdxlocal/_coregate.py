# -*- coding: utf-8 -*-
"""_coregate.py — SDK→CORE 的唯一懒加载闸门（私有模块，勿直接使用）。

拆包纪律：SDK 树源码可见，CORE 实现随 wheel 以编译产物分发。
SDK 模块（pro/api/public）在**模块顶层不得 import 任何 core 符号**，
统一经 ``core()`` 首次调用时加载——保证：

1. 源码检出（sdist / git clone 但未装 core wheel）时 ``import tdxlocal``
   与 ``from tdxlocal.pro import pro`` 都能成功（零副作用冷导入）；
2. 真正调用接口时若 core 缺失，抛**自解释** ImportError 而非裸栈。
"""
from __future__ import annotations

import sys
from typing import Any

_CORE: Any = None

_CORE_HINT = (
    "tdxlocal core 未随当前环境安装（GitHub 源码检出 / sdist 只含 SDK）。"
    "请 `pip install tdxlocal` 安装含编译 core 的 wheel；"
    "开发环境在仓库根执行 `pip install -e .`。"
)


def core() -> Any:
    """返回 tdxlocal_core 模块；缺失时抛自解释 ImportError（结果缓存）。"""
    global _CORE
    if _CORE is None:
        try:
            import tdxlocal_core as m
        except ImportError as e:                       # pragma: no cover
            raise ImportError(_CORE_HINT) from e
        _CORE = m
    return _CORE


def core_available() -> bool:
    """探测 core 是否可导入（供自检 / 示例降级提示用；不缓存结果）。"""
    if "tdxlocal_core" in sys.modules:
        return True
    try:
        import tdxlocal_core  # noqa: F401
        return True
    except ImportError:
        return False
