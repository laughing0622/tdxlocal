# -*- coding: utf-8 -*-
"""build_lib.py — 发布构建/校验共享函数（本地发版构建 与 CI SDK 构建共用）。

单一事实源（全部从这里派生，构建脚本里不再各写一份模板）：

- 版本号：``src/tdxlocal/__init__.py`` 的 ``__version__``（唯一来源）。
- 元数据：根 ``pyproject.toml``（extras / urls / classifiers / license）。
  发版 wheel 的 stage pyproject = 根 pyproject + ``[tool.setuptools]``
  两包配置 + ``[tool.setuptools.package-data]``；SDK-only 的 stage pyproject
  = 根 pyproject + 单包配置。extras/urls/classifiers 因此不会被丢掉。
- 验证：``verify_artifacts`` 一份判定，供 build / --check / CI 共用。
  检查项：core 源码 0 泄漏 / SDK 模块数 == 源码树 / core .pyc 数 == 构建源
  .py 数（≥1，防「想要的目录传错」）/ 每个 pyc 字节码版本与当前解释器一致 /
  co_filename 无绝对路径 / 模块+函数+类 docstring 全剥 / sdist 0 core 源码 /
  METADATA 的 extras、依赖声明、Version 与仓库一致。
"""
from __future__ import annotations

import ast
import importlib.util
import marshal
import re
import sys
import tarfile
import types
import zipfile
from pathlib import Path

try:                                   # Python >= 3.11
    import tomllib
except ModuleNotFoundError:            # pragma: no cover - 3.9/3.10
    import tomli as tomllib            # type: ignore[no-redef]

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "build_pyc" / "stage_dist"
# 打包用 setuptools：PEP 639（license 走 SPDX 表达式 + license-files）。
# 上限锁 minor，防上游破坏性变更突袭（2026-12-25 实测 77/78/80 均可构建）。
BUILD_SYSTEM_REQUIRES = ["setuptools>=77,<81"]
MIN_PY = (3, 9)
MAX_PY = (3, 13)
# 发版矩阵：宣称支持 3.9–3.13；每个版本一份 wheel（core .pyc 只被同小版本加载）。
TARGET_VERSIONS = ("3.9", "3.10", "3.11", "3.12", "3.13")


def read_root_pyproject(root: Path | None = None) -> dict:
    root = root or ROOT
    with open(root / "pyproject.toml", "rb") as f:
        return tomllib.load(f)


def read_version(root: Path | None = None) -> str:
    root = root or ROOT
    text = (root / "src" / "tdxlocal" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.M)
    assert m, "__version__ 未在 src/tdxlocal/__init__.py 中定义（版本单源）"
    return m.group(1)


def list_sdk_modules(root: Path | None = None) -> list[str]:
    root = root or ROOT
    return sorted(p.name for p in (root / "src" / "tdxlocal").glob("*.py"))


def list_core_modules(core_dir: Path) -> list[str]:
    return sorted(p.name for p in Path(core_dir).glob("*.py"))


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k} = {_toml_value(x)}" for k, x in v.items()) + "}"
    raise TypeError(f"无法序列化 TOML 值：{type(v)!r}")


def _render_optional_dependencies(extras: dict) -> list[str]:
    lines = ["[project.optional-dependencies]"]
    for extra, deps in extras.items():
        lines.append(f"{extra} = {_toml_value(list(deps))}")
    return lines


def render_pyproject(root: Path | None, *, kind: str) -> str:
    """从根 pyproject 派生 stage pyproject（kind='wheel' | 'sdist' | 'ci'）。

    - wheel：双包（tdxlocal + tdxlocal_core），core 仅 .pyc + data/*.json；
    - sdist / ci：单包（tdxlocal）。ci 的用途是 CI 里的 SDK-only 流程验证，
      与 sdist 同形态。
    """
    root = root or ROOT
    data = read_root_pyproject(root)
    project = data["project"]
    extras = project.get("optional-dependencies", {})
    classifiers = project.get("classifiers", [])
    urls = project.get("urls", {})

    out: list[str] = [
        "[build-system]",
        f"requires = {_toml_value(BUILD_SYSTEM_REQUIRES)}",
        'build-backend = "setuptools.build_meta"',
        "",
        "[project]",
        f'name = {_toml_value(project["name"])}',
        f'version = {_toml_value(read_version(root))}',
    ]
    for key in ("description", "readme", "requires-python"):
        if key in project:
            out.append(f"{key} = {_toml_value(project[key])}")
    out.append(f'license = {_toml_value(project.get("license", "MIT"))}')
    if "license-files" in project:
        out.append(f'license-files = {_toml_value(project["license-files"])}')
    out.append(f'dependencies = {_toml_value(project.get("dependencies", []))}')
    if classifiers:
        out.append("classifiers = [")
        out.extend(f"    {_toml_value(c)}," for c in classifiers)
        out.append("]")
    if extras:
        out.extend(_render_optional_dependencies(extras))
    if urls:
        out.append("")
        out.append("[project.urls]")
        out.extend(f"{k} = {_toml_value(v)}" for k, v in urls.items())
    out.append("")
    out.append("[tool.setuptools]")
    if kind == "wheel":
        out.append('packages = ["tdxlocal", "tdxlocal_core"]')
        out.append('package-dir = {"" = "src"}')
        out.append("")
        out.append("[tool.setuptools.package-data]")
        out.append('tdxlocal_core = ["*.pyc", "data/*.json"]')
    else:
        out.append('packages = ["tdxlocal"]')
        out.append('package-dir = {"" = "src"}')
    return "\n".join(out) + "\n"


# ── docstring 剥离 ────────────────────────────────────────────────────────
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


# ── .pyc 检查（按模块/类/函数语义，不拿 co_consts[0] 一刀切）────────────
def _is_docstring_const(code: types.CodeType) -> bool:
    """模块/类/函数的 docstring 判定：co_consts[0] 为 str 且不等于函数名。

    匿名 code（<genexpr>/<lambda>/<listcomp> 等）没有 docstring 概念，跳过；
    它们的 co_consts[0] 可能是普通字符串常量（如 'low'）。
    带 docstring 的类/函数的 code.co_name 与 docstring 文本不相同，可据此排除
    「同名首常量」这种巧合；模块名是 ``<module>``。
    """
    if not (code.co_consts and isinstance(code.co_consts[0], str)):
        return False
    if code.co_name.startswith("<"):
        return False
    return code.co_consts[0] != code.co_name


def _walk_code(code: types.CodeType, prefix: str = ""):
    name = prefix + code.co_name
    yield name, code
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            yield from _walk_code(c, prefix + code.co_name + ".")


def pyc_report(data: bytes) -> dict:
    """单个 .pyc 的检查结果：docstring 残留位置、魔术数、绝对路径。"""
    out = {"docstrings": [], "magic": data[:4].hex(),
           "for_this_interpreter": False, "abs_files": []}
    if len(data) < 16:
        out["docstrings"] = ["<too short>"]
        out["abs_files"] = ["<too short>"]
        return out
    code = marshal.loads(data[16:])
    docs: list[str] = []
    abs_files: list[str] = []
    for name, c in _walk_code(code):
        if _is_docstring_const(c):
            docs.append(name)
        fn = c.co_filename or ""
        if re.match(r"^[A-Za-z]:[\\/]", fn) or fn.startswith("/"):
            abs_files.append(fn)
    out.update(docstrings=docs, magic=data[:4].hex(),
               for_this_interpreter=data[:4] == importlib.util.MAGIC_NUMBER,
               abs_files=sorted(set(abs_files)))
    return out


# ── 产物核验（单一判定，build / --check / CI 共用）──────────────────────
def _metadata_from_wheel(wheel: Path) -> str:
    with zipfile.ZipFile(wheel) as z:
        names = [n for n in z.namelist() if n.endswith(".dist-info/METADATA")]
        assert len(names) == 1, f"METADATA 不唯一：{names}"
        return z.read(names[0]).decode("utf-8")


def verify_artifacts(wheel: Path, sdist: Path | None, *, root: Path | None = None,
                     expect_core: bool = True,
                     expected_sdk: int | None = None,
                     expected_pyc: int | None = None,
                     allow_foreign_magic: bool = False,
                     wheel_tag: str = "py3") -> dict:
    """对构建产物做完整清单判定，返回报告（含 ok 与逐项明细）。

    expect_core=True：正式发版 wheel 必须带全部 core .pyc；
      - expected_pyc 给定时要求 core .pyc 数量与其相等（构建源模块数）；
      - 未给定时只要求非空，并从 wheel 名单回读 core_modules。
      - allow_foreign_magic=True：只读核验模式（当前解释器 ≠ 目标版本），
        不判字节码版本一致；构建时用默认 False + 目标解释器判定。
    expect_core=False：CI SDK-only wheel（无 core）。
    """
    root = root or ROOT
    wheel = Path(wheel)
    sdist = Path(sdist) if sdist else None
    version = read_version(root)
    sdk_expected = list_sdk_modules(root)
    report: dict = {"wheel": wheel.name, "version": version,
                    "sdk_expected": len(sdk_expected), "problems": []}
    problems: list[str] = report["problems"]
    if wheel.name != f"py_tdxlocal-{version}-{wheel_tag}-none-any.whl":
        problems.append(f"wheel 文件名与版本/tag 不一致：{wheel.name}（期望 tag {wheel_tag}）")
    with zipfile.ZipFile(wheel) as z:
        names = z.namelist()
    core_py = [n for n in names if n.startswith("tdxlocal_core/") and n.endswith(".py")]
    core_pyc = [n for n in names if n.startswith("tdxlocal_core/") and n.endswith(".pyc")]
    sdk_py = [n for n in names if n.startswith("tdxlocal/") and n.endswith(".py")]
    core_data = [n for n in names if n.startswith("tdxlocal_core/data/") and n.endswith(".json")]
    report.update(core_py_count=len(core_py), core_pyc_count=len(core_pyc),
                  sdk_py_count=len(sdk_py), core_data_count=len(core_data))
    if core_py:
        problems.append(f"core 源码泄漏进 wheel：{core_py[:5]}")
    if sorted(n.rsplit("/", 1)[-1] for n in sdk_py) != sdk_expected:
        problems.append(f"SDK .py 与源码树不一致：{len(sdk_py)} vs {len(sdk_expected)}")
    if expected_sdk is not None and len(sdk_py) != expected_sdk:
        problems.append(f"SDK .py 数量 {len(sdk_py)} ≠ 期望 {expected_sdk}")
    if expect_core:
        if not core_pyc:
            problems.append("wheel 里没有任何 core .pyc（废 wheel）")
        elif expected_pyc is not None and len(core_pyc) != expected_pyc:
            problems.append(f"core .pyc 数量 {len(core_pyc)} ≠ 构建源模块数 {expected_pyc}"
                            "（CORE_SRC_DIR 传错层级？）")
        if not core_data:
            problems.append("wheel 缺 core 数据文件（data/*.json）")
        docs_total: list[str] = []
        abs_total: list[str] = []
        magic_bad: list[str] = []
        for p in core_pyc:
            with zipfile.ZipFile(wheel) as z:
                data = z.read(p)
            magic_hex = data[:4].hex()
            if data[:4] != importlib.util.MAGIC_NUMBER:
                magic_bad.append(f"{p}={magic_hex}")
                # 跨版本 .pyc 无法在本解释器 marshal 反序列化：跳过深查，
                # 深查由目标解释器在构建时（_verify_for_target）完成。
                continue
            r = pyc_report(data)
            docs_total.extend(f"{p}:{d}" for d in r["docstrings"])
            abs_total.extend(f"{p}:{a}" for a in r["abs_files"])
        report.update(docstring_survivors=docs_total[:20],
                      abs_path_pyc=abs_total[:5], magic_mismatch=magic_bad[:5])
        if docs_total:
            problems.append(f"core .pyc docstring 残留 {len(docs_total)} 处：{docs_total[:5]}")
        if abs_total:
            problems.append(f"core .pyc co_filename 含绝对路径：{abs_total[:3]}")
        if magic_bad and not allow_foreign_magic:
            problems.append(
                f"core .pyc 与当前解释器 {sys.version_info.major}.{sys.version_info.minor}"
                f" 不匹配（字节码版本）：{magic_bad[:3]}")
        if magic_bad and allow_foreign_magic:
            report["magic_foreign_ok"] = True
        if core_pyc:
            report["core_modules"] = sorted(n.rsplit("/", 1)[-1][:-4] for n in core_pyc)
    if sdist is not None:
        with tarfile.open(sdist) as t:
            members = t.getnames()
        bad = [m for m in members if "tdxlocal_core" in m and m.endswith(".py")]
        report["sdist_core_py"] = len(bad)
        report["sdist_members"] = len(members)
        if bad:
            problems.append(f"sdist 含 core 源码：{bad[:5]}")
    md = _metadata_from_wheel(wheel)
    root_data = read_root_pyproject(root)
    extras = root_data["project"].get("optional-dependencies", {})
    got_extras = sorted({l.split(":", 1)[1].strip() for l in md.splitlines()
                         if l.startswith("Provides-Extra:")})
    if sorted(extras) != got_extras:
        problems.append(f"wheel METADATA extras 与 pyproject 不一致：{got_extras} vs {sorted(extras)}")
    for extra, deps in extras.items():
        for dep in deps:
            needle = f'Requires-Dist: {dep}; extra == "{extra}"'
            if needle not in md:
                problems.append(f"METADATA 缺依赖声明：{needle}")
    if f"Version: {version}" not in md:
        problems.append(f"METADATA Version 与 __version__={version} 不一致")
    if "TODO-ACCOUNT" in md:
        problems.append("METADATA 仍含占位账号 TODO-ACCOUNT")
    report["ok"] = not problems
    return report
