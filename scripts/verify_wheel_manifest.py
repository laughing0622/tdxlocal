# -*- coding: utf-8 -*-
"""verify_wheel_manifest.py — CI 产物清单断言（B2 加固步）。

对 dist/ 下的 wheel 断言：
1. ``tdxlocal_core/`` 无 ``.py`` 源码（发版 wheel）/ 全部缺席（CI SDK wheel）；
2. SDK 树 .py 数量完整；
3. 若存在 core .pyc，抽验 ``__doc__`` 为空（B4 docstring 剥离生效）。
"""
from __future__ import annotations

import importlib.util
import marshal
import sys
import zipfile
from pathlib import Path

DIST = Path(sys.argv[1] if len(sys.argv) > 1 else "dist")


def pyc_has_doc(data: bytes) -> bool:
    """粗验 .pyc 顶层 docstring 是否为空（读 marshal 头后的 code object）。"""
    try:
        code = marshal.loads(data[16:])
    except Exception:
        return True                      # 解不动按有嫌疑处理
    return bool(code.co_consts and isinstance(code.co_consts[0], str)
                and code.co_consts[0])


def main() -> int:
    wheels = sorted(DIST.glob("tdxlocal-*.whl"))
    assert wheels, "dist/ 无 wheel"
    wheel = wheels[-1]
    with zipfile.ZipFile(wheel) as z:
        names = z.namelist()
    core_py = [n for n in names if n.startswith("tdxlocal_core/")
               and n.endswith(".py")]
    core_pyc = [n for n in names if n.startswith("tdxlocal_core/")
                and n.endswith(".pyc")]
    sdk_py = [n for n in names if n.startswith("tdxlocal/")
              and n.endswith(".py")]
    assert not core_py, f"core 源码泄漏进 wheel：{core_py[:5]}"
    assert len(sdk_py) >= 13, f"SDK .py 数量异常：{len(sdk_py)}"
    # B4：发版 wheel（带 core .pyc）时抽验 docstring 剥离
    doc_fail: list[str] = []
    if core_pyc:
        with zipfile.ZipFile(wheel) as z:
            for n in core_pyc:
                if pyc_has_doc(z.read(n)):
                    doc_fail.append(n)
    assert not doc_fail, f"core .pyc 仍带 docstring：{doc_fail[:5]}"
    print(f"MANIFEST OK: {wheel.name} core_py=0 core_pyc={len(core_pyc)} "
          f"sdk_py={len(sdk_py)} docstring_stripped={bool(core_pyc)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
