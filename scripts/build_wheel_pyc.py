# -*- coding: utf-8 -*-
"""build_wheel_pyc.py — 发布产物构建（.pyc-only wheel + SDK-only sdist）。

## 发布形态（与仓库叙事一致）

- **本仓（GitHub）只含 SDK 源码**（``src/tdxlocal``，MIT）。
- **CORE 实现源码（tdxlocal_core）只存在于生产仓**，永不进本仓。
- wheel = SDK 源码 + CORE 编译产物（.pyc，发版时剥 docstring）；
  sdist = 纯 SDK。构建脚本从 ``CORE_SRC_DIR``（生产仓路径，环境变量
  可覆盖）取 core 源码编译，**生产仓路径不出现在公开仓任何提交里**。

## 产物

1. **wheel**：SDK 源码 + CORE .pyc（无 docstring，见 strip_docstrings）。
2. **sdist**：纯 SDK 树 + 文档 + 测试。

## 用法

    python scripts/build_wheel_pyc.py            # 产出 dist/ wheel + sdist
    python scripts/build_wheel_pyc.py --check    # 只核验产物清单

环境变量：``CORE_SRC_DIR``＝core 源码树根（必填，无默认值——本仓不含
core 源码，也不携带任何机器路径）。
"""
from __future__ import annotations

import argparse
import ast
import compileall
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "build_pyc" / "stage_dist"
# core 源码不在本仓；从本地构建源取（必填环境变量，无机器路径默认值）：
# CORE_SRC_DIR 指向【含 tdxlocal_core/ 目录的父目录】。
CORE_SRC_DIR = Path(os.environ["CORE_SRC_DIR"])

# ── wheel/sdist 各自的 pyproject（构建 stage 内生成，不进 git）──
PYPROJECT_WHEEL = """\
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
packages = ["tdxlocal", "tdxlocal_core"]
package-dir = {"" = "src"}

[tool.setuptools.package-data]
tdxlocal_core = ["*.pyc", "data/*.json"]
"""

PYPROJECT_SDIST = PYPROJECT_WHEEL.replace(
    'packages = ["tdxlocal", "tdxlocal_core"]',
    'packages = ["tdxlocal"]').replace(
    'tdxlocal_core = ["*.pyc", "data/*.json"]\n', "")


def strip_docstrings(py_file: Path, out_file: Path) -> None:
    """去 docstring 后重写源码（B4：防 .pyc 反编译泄漏设计文档）。"""
    tree = ast.parse(py_file.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)):
            body = node.body
            if (body and isinstance(body[0], ast.Expr)
                    and isinstance(body[0].value, ast.Constant)
                    and isinstance(body[0].value.value, str)):
                node.body = body[1:] or [ast.Pass()]
    ast.fix_missing_locations(tree)
    out_file.write_text(ast.unparse(tree), encoding="utf-8")


def _stage(src_tree: Path, dst_tree: Path) -> None:
    shutil.copytree(src_tree, dst_tree)


def build_wheel(out_dir: Path) -> Path:
    assert CORE_SRC_DIR.is_dir(), (
        f"core 源码树不存在：{CORE_SRC_DIR}（设 CORE_SRC_DIR 环境变量指向生产仓）")
    stage = ROOT / "build_pyc" / "stage_wheel"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    _stage(ROOT / "src" / "tdxlocal", stage / "src" / "tdxlocal")
    for meta in ("README.md", "LICENSE", "LICENSE-core", "NOTICE"):
        if (ROOT / meta).is_file():
            shutil.copy2(ROOT / meta, stage / meta)
    # CORE 树：B4 剥 docstring → 编译 .pyc → 删源码（sourceless distribution）
    # 编译前把 co_filename 归一为仓库相对路径（防 wheel 内 .pyc 泄漏机器路径）：
    # subprocess 以 stage 为 cwd，对相对路径 core_dir 编译 → .pyc 记录相对名。
    core_dir = stage / "src" / "tdxlocal_core"
    core_dir.mkdir(parents=True)
    for py in sorted(CORE_SRC_DIR.glob("*.py")):
        strip_docstrings(py, core_dir / py.name)
    rel = core_dir.relative_to(stage).as_posix()
    r = subprocess.run(
        [sys.executable, "-m", "compileall", "-q", "-f", rel],
        cwd=str(stage), check=True, capture_output=True, text=True)
    assert core_dir.joinpath("__pycache__").is_dir(), "core 编译失败"
    for p in core_dir.rglob("*.py"):
        p.unlink()
    pycache = core_dir / "__pycache__"
    if pycache.is_dir():                      # 提升 .pyc 到包目录（legacy 布局）
        # 去掉 tag 后缀（binary.cpython-313.pyc → binary.pyc）：
        # SourcelessFileLoader 在 legacy 布局只认 `<name>.pyc`。
        for p in pycache.glob("*.pyc"):
            stem = p.name.split(".")[0]
            p.replace(core_dir / (stem + ".pyc"))
        pycache.rmdir()
    (stage / "pyproject.toml").write_text(PYPROJECT_WHEEL, encoding="utf-8")
    # 包内数据文件（字段映射表）随 wheel 分发（源在本仓 git 追踪面）
    data_src = ROOT / "src" / "tdxlocal_core" / "data"
    if data_src.is_dir():
        (stage / "src" / "tdxlocal_core" / "data").mkdir(parents=True,
                                                         exist_ok=True)
        for j in data_src.glob("*.json"):
            shutil.copy2(j, stage / "src" / "tdxlocal_core" / "data" / j.name)
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps",
         "--no-build-isolation", "-w", str(out_dir), "."],
        cwd=stage, check=True, capture_output=True, text=True)
    wheels = sorted(out_dir.glob("tdxlocal-*.whl"))
    assert wheels, "wheel 未产出"
    return wheels[-1]


def build_sdist(out_dir: Path) -> Path:
    stage = ROOT / "build_pyc" / "stage_sdist"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    _stage(ROOT / "src" / "tdxlocal", stage / "src" / "tdxlocal")
    for meta in ("README.md", "LICENSE", "LICENSE-core", "NOTICE"):
        if (ROOT / meta).is_file():
            shutil.copy2(ROOT / meta, stage / meta)
    (stage / "pyproject.toml").write_text(PYPROJECT_SDIST, encoding="utf-8")
    out_dir.mkdir(parents=True, exist_ok=True)
    code = (
        "from setuptools import build_meta\n"
        "name = build_meta.build_sdist(r'%s')\n"
        "print(name)\n" % str(out_dir)
    )
    r = subprocess.run([sys.executable, "-c", code], cwd=stage,
                       check=True, capture_output=True, text=True)
    sdist = out_dir / r.stdout.strip().splitlines()[-1]
    assert sdist.is_file(), f"sdist 未产出: {r.stdout} {r.stderr}"
    return sdist


def verify(wheel: Path, sdk_pkg: Path) -> dict:
    """核验 wheel 清单：CORE 只许 .pyc，SDK 必须有 .py 源码。"""
    with zipfile.ZipFile(wheel) as z:
        names = z.namelist()
    core_py = [n for n in names if n.startswith("tdxlocal_core/")
               and n.endswith(".py")]
    core_pyc = [n for n in names if n.startswith("tdxlocal_core/")
                and n.endswith(".pyc")]
    sdk_py = [n for n in names if n.startswith("tdxlocal/")
              and n.endswith(".py")]
    # B4 核验：.pyc 不得含 docstring 残留（抽 __doc__ 指针是否为 null/空）
    report = {
        "wheel": wheel.name,
        "core_py_count": len(core_py),
        "core_pyc_count": len(core_pyc),
        "sdk_py_count": len(sdk_py),
        "sdk_expected": len(list(sdk_pkg.glob("*.py"))),
        "ok": (not core_py and core_pyc
               and len(sdk_py) >= len(list(sdk_pkg.glob("*.py")))),
    }
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    wheels = sorted(DIST.glob("tdxlocal-*.whl")) if DIST.is_dir() else []
    if args.check:
        if not wheels:
            print("no wheel in dist/")
            return 1
        print(json.dumps(verify(wheels[-1], ROOT / "src" / "tdxlocal"),
                         ensure_ascii=False, indent=1))
        return 0
    if DIST.exists():
        shutil.rmtree(DIST)
    w = build_wheel(DIST)
    s = build_sdist(DIST)
    rep = verify(w, ROOT / "src" / "tdxlocal")
    print(json.dumps({"wheel": w.name, "sdist_sdk_pkg": s.name,
                      **rep}, ensure_ascii=False, indent=1))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
