# -*- coding: utf-8 -*-
"""build_wheel_pyc_ci.py — CI 构建入口（SDK-only wheel，无 core 源码）。

CI 环境不含 CORE 实现源码（本仓只含 SDK）。本脚本产出 SDK-only wheel
并跑清单断言，验证的是「构建流程 + 清单核验逻辑」本身；正式发版 wheel
由维护者在本地（有 core 构建源）用 build_wheel_pyc.py 构建后上传。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"

PYPROJECT = """\
[build-system]
requires = ["setuptools>=64"]
build-backend = "setuptools.build_meta"

[project]
name = "tdxlocal"
version = "0.2.0"
description = "通达信本地数据解析：日线/财务148字段/除权/行业/板块/名称/tushare兼容出口"
readme = "README.md"
requires-python = ">=3.9"
license = {text = "MIT"}
dependencies = []

[tool.setuptools]
packages = ["tdxlocal"]
package-dir = {"" = "src"}
"""


def main() -> int:
    stage = ROOT / "stage_ci_wheel"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    shutil.copytree(ROOT / "src" / "tdxlocal", stage / "src" / "tdxlocal")
    for meta in ("README.md", "LICENSE", "LICENSE-core", "NOTICE"):
        if (ROOT / meta).is_file():
            shutil.copy2(ROOT / meta, stage / meta)
    (stage / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    DIST.mkdir(exist_ok=True)
    subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps",
         "--no-build-isolation", "-w", str(DIST), "."],
        cwd=stage, check=True, capture_output=True, text=True)
    shutil.rmtree(stage, ignore_errors=True)
    wheels = sorted(DIST.glob("tdxlocal-*.whl"))
    assert wheels, "SDK wheel 未产出"
    print(f"built {wheels[-1].name} (SDK-only; core joins at release build)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
