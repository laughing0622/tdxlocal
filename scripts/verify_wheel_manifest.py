# -*- coding: utf-8 -*-
"""verify_wheel_manifest.py — 产物清单断言（CI 与本地共用）。

用法：python scripts/verify_wheel_manifest.py dist/ [--expect-core N]

对 dist/ 下的 wheel（取最新一份）用 build_lib.verify_artifacts 判定：
- core .py 源码 0 泄漏；
- SDK .py 数量与源码树一致；
- 若带 core（发版 wheel）：core .pyc 数量 == 期望（--expect-core，或文件里的
  名单非空）、字节码版本与当前解释器一致、co_filename 无绝对路径、
  模块/类/函数 docstring 已剥净；与 wheel 同目录若有 sdist 则 sdist 0 core 源码；
- METADATA 的 extras / 依赖声明 / Version 与仓库一致。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_lib as lib  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dist", nargs="?", default="dist")
    ap.add_argument("--expect-core", type=int, default=None,
                    help="期望的 core .pyc 数量（发版 wheel 常用 31）")
    ap.add_argument("--sdk-only", action="store_true",
                    help="CI SDK-only wheel（无 core）")
    args = ap.parse_args(argv)
    dist = Path(args.dist)
    wheels = sorted(dist.glob("py_tdxlocal-*.whl"))
    assert wheels, f"{dist} 下无 wheel"
    whl = wheels[-1]
    sdists = sorted(dist.glob("py_tdxlocal-*.tar.gz"))
    sdist = sdists[-1] if sdists else None
    rep = lib.verify_artifacts(
        whl, sdist, expect_core=not args.sdk_only,
        expected_pyc=args.expect_core)
    print(json.dumps({k: rep[k] for k in rep if k != "problems"}, ensure_ascii=False))
    if not rep["ok"]:
        for p in rep["problems"]:
            print("PROBLEM:", p)
        return 1
    print(f"MANIFEST OK: {whl.name} core_py=0 core_pyc={rep.get('core_pyc_count', 0)} "
          f"sdk_py={rep['sdk_py_count']} docstring_stripped={not rep.get('docstring_survivors')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
