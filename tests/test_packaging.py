# -*- coding: utf-8 -*-
"""test_packaging.py — 让「零核心依赖」变成断言，而不是 README 里的一句话。

背景：`pyproject.toml` 原本写着 `dependencies = []`，而代码里确实有
pandas / numpy / requests / yaml / pytdx 的 import。两边是否一致，之前没人
验证过——评审者只能信描述。

本文件做三件事：

1. **顶层第三方 import 必须登记归属 extra**（AST 扫描，不执行代码）。
2. **extra 声明必须与归属映射一致**（读 pyproject，双向校验）。
3. **核心模块在屏蔽 site-packages 的解释器里必须可导入**（`python -S`），
   并附带一个反例：该解释器下 `import pandas` 必须失败，否则说明冒烟本身
   是空转。
"""
from __future__ import annotations

import ast
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

try:                                     # 3.11+ 标准库；3.9/3.10 回退 tomli
    import tomllib
except ModuleNotFoundError:              # pragma: no cover
    import tomli as tomllib              # type: ignore[no-redef]

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
PYPROJECT = ROOT / "pyproject.toml"
PKG = SRC / "tdxlocal"


# 源码检出判定：本文件多数断言针对仓库布局（pyproject + src/ 树）。
# wheel 安装态（拷 tests 到临时目录跑）时这批测试显式 skip：
# 安装态正确性由 CI 的 build job 与陌生人 venv 冒烟负责。
_IS_SOURCE_CHECKOUT = (SRC / "tdxlocal" / "__init__.py").is_file() and PYPROJECT.is_file()
# 编译 core 可导入判定：用 tdxlocal_core 探测（tdxlocal 经 conftest src/ 必然可见）
_INSTALLED_PKG = importlib.util.find_spec("tdxlocal_core") is not None \
    and (importlib.util.find_spec("tdxlocal_core").origin is not None)
_checkout = pytest.mark.skipif(not _IS_SOURCE_CHECKOUT,
                            reason="非源码检出布局（wheel 安装态）")
# 顶层 import 的第三方包 → 它所属的 optional extra。
# 新增第三方顶层 import 而不登记，本测试直接红。
OPTIONAL_IMPORTS: dict[str, str] = {
    "pandas": "df",
    "numpy": "df",
    "requests": "net",
    "yaml": "jsl",
    "pytdx": "pytdx",
    "tushare": "tushare",
}

# 发行包名（pip 名）与 import 名不同的映射
DIST_NAME = {"yaml": "pyyaml"}

# SDK 树：源码可见、无 core 也必须可导入（对外承诺的最小面）
SDK_ONLY_MODULES = [
    "tdxlocal",
    "tdxlocal.api",
    "tdxlocal.pro",
    "tdxlocal.public",
    "tdxlocal.units",
    "tdxlocal.holidays",
    "tdxlocal.volume",
    "tdxlocal.quality",
    "tdxlocal.checker",
    "tdxlocal.tushare_ref",
    "tdxlocal.pool",
    "tdxlocal.creds",
]

# CORE 模块清单（30 个；与 src/tdxlocal_core 一一对应）
CORE_MODULE_NAMES = [
    "adjust", "alert_file", "alerts", "binary", "blocks", "cyq", "dbf",
    "exhq", "extern_feed", "financial", "funds", "g4day", "gbbq",
    "gbbq_cache", "gbbq_crypto", "hk", "hk_fallback", "fundnav",
    "jsl_conditions", "market_price", "minute_bulk", "names", "net",
    "panel", "t0pool", "ts", "update", "wire", "writer", "zhb",
]

# 装上 wheel（含编译 core）后必须可导入的全量模块
FULL_MODULES = (SDK_ONLY_MODULES + ["tdxlocal_core"]
                + [f"tdxlocal_core.{m}" for m in CORE_MODULE_NAMES])


def _pyproject() -> dict:
    return tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))


def _top_level_imports() -> dict[str, list[str]]:
    """{第三方包名: [出现该 import 的模块文件, ...]}（只看顶层，不含函数内延迟导入）。"""
    found: dict[str, list[str]] = {}
    stdlib = set(sys.stdlib_module_names)
    for path in sorted(PKG.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:      # 包内相对 import
                    continue
                names = [(node.module or "").split(".")[0]]
            else:
                continue
            for name in names:
                if not name or name in stdlib or name == "__future__":
                    continue
                if name.startswith("tdxlocal"):
                    continue
                found.setdefault(name, []).append(path.name)
    return found


def _normalize(spec: str) -> str:
    """'pandas>=1.5' → 'pandas'；'PyYAML' → 'pyyaml'。"""
    for sep in ("[", ";", ">", "<", "=", "!", "~", " "):
        spec = spec.split(sep)[0]
    return spec.strip().lower()


# ── 1. 顶层第三方 import 必须登记 ────────────────────────────────
_checkout
def test_every_top_level_third_party_import_is_declared():
    found = _top_level_imports()
    undeclared = {mod: files for mod, files in found.items() if mod not in OPTIONAL_IMPORTS}
    assert not undeclared, (
        "以下顶层第三方 import 未登记 extra → 描述与代码不一致："
        + "; ".join(f"{m} (in {', '.join(f)})" for m, f in undeclared.items())
    )


# ── 2. extra 与映射双向一致 ───────────────────────────────────────
_checkout
@pytest.mark.skipif(not _IS_SOURCE_CHECKOUT,
                    reason="非源码检出布局")
def test_extra_declarations_match_import_map():
    extras = _pyproject()["project"]["optional-dependencies"]
    by_extra: dict[str, set[str]] = {}
    for pkg, extra in OPTIONAL_IMPORTS.items():
        by_extra.setdefault(extra, set()).add(DIST_NAME.get(pkg, pkg))

    for extra, want in by_extra.items():
        assert extra in extras, f"extra `{extra}` 在 pyproject 中不存在"
        have = {_normalize(s) for s in extras[extra]}
        missing = want - have
        assert not missing, f"extra `{extra}` 缺少声明：{sorted(missing)}（当前：{sorted(have)}）"

    # `all` 必须覆盖所有 extra 的并集
    all_have = {_normalize(s) for s in extras.get("all", [])}
    union = set().union(*by_extra.values())
    assert union <= all_have, f"extra `all` 未覆盖：{sorted(union - all_have)}"


_checkout
@pytest.mark.skipif(not _IS_SOURCE_CHECKOUT,
                    reason="非源码检出布局")
def test_core_dependencies_stay_empty():
    """核心依赖为空是硬承诺；要加就显式改这条测试并写理由。"""
    assert _pyproject()["project"]["dependencies"] == []


# ── 拆包边界守卫：SDK 树禁直连 CORE 模块 ────────────────────────
_checkout
def test_sdk_tree_never_imports_core_modules():
    """AST 扫描 SDK 树：禁止 `from .{core}` / `from tdxlocal.{core}` /
    `from tdxlocal_core.{core}` 这类绕过门面的直连；CORE 一律经
    `_coregate.core()` 闸门或 `tdxlocal_core` 冻结符号访问。"""
    core_set = set(CORE_MODULE_NAMES)
    violations: list[str] = []
    for path in sorted(PKG.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    head = a.name.split(".")[0]
                    sub = a.name.split(".")[1] if "." in a.name else ""
                    if head == "tdxlocal" and sub in core_set:
                        violations.append(f"{path.name}: import {a.name}")
                    if head == "tdxlocal_core" and sub in core_set:
                        violations.append(f"{path.name}: import {a.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.level:                      # 相对 import
                    mod = node.module or ""
                    if mod.split(".")[0] in core_set:
                        violations.append(f"{path.name}: from {mod} import …")
                    elif not mod:
                        for a in node.names:
                            if a.name in core_set:
                                violations.append(
                                    f"{path.name}: from . import {a.name}")
                    continue
                mod = (node.module or "").split(".")
                if mod[0] == "tdxlocal" and len(mod) > 1 and mod[1] in core_set:
                    violations.append(f"{path.name}: from {'.'.join(mod)} import …")
                if mod[0] == "tdxlocal_core" and len(mod) > 1 and mod[1] in core_set:
                    violations.append(f"{path.name}: from {'.'.join(mod)} import …")
    assert not violations, "SDK 树出现绕过 core 门面的直连 import：\n" + "\n".join(violations)


@pytest.mark.skipif(not _INSTALLED_PKG, reason="core 未安装（本仓源码检出无 core；装 wheel 后生效）")
def test_core_all_symbols_resolve():
    """冻结边界无死符号：__all__ 里每个符号都能真实解析。"""
    import tdxlocal_core

    dead = [n for n in tdxlocal_core.__all__
            if getattr(tdxlocal_core, n, None) is None]
    assert not dead, f"__all__ 存在死符号：{dead}"


_checkout
@pytest.mark.skipif(not _IS_SOURCE_CHECKOUT,
                    reason="非源码检出布局")
@pytest.mark.skipif(not _INSTALLED_PKG, reason="core 未安装（本仓源码检出无 core；装 wheel 后生效）")
def test_sdk_core_symbol_usage_within_frozen_all():
    """R2：SDK 树 `from tdxlocal_core import X` 的每个 X ⊆ 冻结 __all__。"""
    import tdxlocal_core

    frozen = set(tdxlocal_core.__all__)
    used: set[str] = set()
    for path in sorted(PKG.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if (isinstance(node, ast.ImportFrom) and not node.level
                    and node.module == "tdxlocal_core"):
                used.update(a.name for a in node.names)
    unknown = used - frozen
    assert not unknown, f"SDK 使用了冻结边界之外的符号：{sorted(unknown)}"
    assert used, "SDK 树应有经 tdxlocal_core 门面的符号使用"


# ── 3. 屏蔽 site-packages 的冷导入冒烟 ───────────────────────────
def _run_stdlib_only(body: str) -> subprocess.CompletedProcess:
    """在 `python -S`（不加载 site-packages）里执行 body，src 已加入 sys.path。"""
    return _run_py(body, stdlib_only=True)


def _run_py(body: str, *, stdlib_only: bool = False) -> subprocess.CompletedProcess:
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(SRC)!r})\n"
        + body
    )
    args = [sys.executable] + (["-S"] if stdlib_only else []) + ["-c", code]
    env = dict(os.environ)
    core_env = os.environ.get("CORE_SRC_DIR", "").strip()
    if core_env and Path(core_env, "__init__.py").is_file():
        env["PYTHONPATH"] = str(Path(core_env).parent) + os.pathsep \
            + env.get("PYTHONPATH", "")
    return subprocess.run(
        args,
        capture_output=True, text=True, timeout=120, env=env,
    )


_checkout
@pytest.mark.skipif(not _IS_SOURCE_CHECKOUT,
                    reason="安装态 -S 子进程屏蔽 site-packages，本断言只对源码检出局有意义")
def test_sdk_modules_import_without_site_packages():
    body = "\n".join(f"import {m}" for m in SDK_ONLY_MODULES) + "\nprint('OK')\n"
    r = _run_stdlib_only(body)
    assert r.returncode == 0, (
        "核心模块在纯标准库环境不可导入（说明核心出现了未声明的第三方依赖）：\n"
        f"stdout={r.stdout}\nstderr={r.stderr[-2000:]}"
    )
    assert r.stdout.strip().endswith("OK")


def _block_core_finder() -> str:
    """遮蔽 tdxlocal_core 的 meta_path finder（模拟源码检出无 core）。"""
    return (
        "import importlib.abc\n"
        "class _NoCore(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        if fullname == 'tdxlocal_core' or fullname.startswith('tdxlocal_core.'):\n"
        "            raise ImportError('blocked: tdxlocal_core masked')\n"
        "        return None\n"
        "sys.meta_path.insert(0, _NoCore())\n"
    )


_checkout
@pytest.mark.skipif(not _IS_SOURCE_CHECKOUT,
                    reason="安装态 -S 子进程屏蔽 site-packages，本断言只对源码检出局有意义")
def test_facade_cold_import_succeeds_without_core():
    """R1①：无 core 环境（遮蔽 tdxlocal_core）下 import tdxlocal.pro
    与 `from tdxlocal.pro import pro` 都必须成功（零副作用冷导入）。"""
    body = (
        _block_core_finder()
        + "import tdxlocal.pro\n"
        + "from tdxlocal.pro import pro\n"
        + "assert type(pro).__name__ == '_LazyPro'\n"
        + "print('OK')\n"
    )
    r = _run_stdlib_only(body)
    assert r.returncode == 0, (
        "无 core 环境下 SDK 门面冷导入失败：\n"
        f"stdout={r.stdout}\nstderr={r.stderr[-2000:]}"
    )
    assert r.stdout.strip().endswith("OK")


_checkout
@pytest.mark.skipif(not _IS_SOURCE_CHECKOUT,
                    reason="安装态 -S 子进程屏蔽 site-packages，本断言只对源码检出局有意义")
def test_facade_call_raises_self_explanatory_without_core():
    """R1②：无 core 环境下调任一门面方法必须抛自解释 ImportError
    （提示 `pip install tdxlocal`），不能是裸 ModuleNotFoundError 栈。"""
    body = (
        _block_core_finder()
        + "from tdxlocal.pro import pro\n"
        + "try:\n"
        + "    pro.daily(ts_code='600000.SH')\n"
        + "except ImportError as e:\n"
        + "    assert 'pip install tdxlocal' in str(e), str(e)\n"
        + "    print('OK')\n"
        + "else:\n"
        + "    raise AssertionError('无 core 时调用必须抛 ImportError')\n"
    )
    r = _run_stdlib_only(body)
    assert r.returncode == 0 and r.stdout.strip().endswith("OK"), (
        f"stdout={r.stdout}\nstderr={r.stderr[-2000:]}"
    )


_checkout
@pytest.mark.skipif(not _INSTALLED_PKG, reason="core 未安装（本仓源码检出无 core；装 wheel 后生效）")
def test_full_modules_import_with_optional_env():
    """装上含编译 core 的环境（editable/源码树）后，全量模块可导入。

    走普通解释器（site-packages 可用）：CORE 模块允许按 extra 声明
    顶层第三方依赖；零依赖承诺只约束 SDK 树（-S 冒烟）。"""
    body = "\n".join(f"import {m}" for m in FULL_MODULES) + "\nprint('OK')\n"
    r = _run_py(body)
    assert r.returncode == 0, (
        "全量模块在纯标准库环境不可导入：\n"
        f"stdout={r.stdout}\nstderr={r.stderr[-2000:]}"
    )
    assert r.stdout.strip().endswith("OK")


_checkout
def test_stdlib_smoke_is_not_vacuous():
    """反例：同一解释器下 import pandas 必须失败，否则冒烟是空转（永远绿）。"""
    r = _run_stdlib_only("import pandas\n")
    assert r.returncode != 0, "`python -S` 未屏蔽 site-packages，冷导入冒烟无效"
    assert "pandas" in (r.stderr or "")


# ── O-02 数据目录三级回退（安装后不再错位）────────────────────
def test_data_root_env_override(monkeypatch, tmp_path):
    from tdxlocal import pro as pro_mod

    monkeypatch.setenv("TDXLOCAL_DATA_DIR", str(tmp_path))
    assert pro_mod._data_root() == tmp_path


def test_data_root_defaults_to_a_data_dir():
    from tdxlocal import pro as pro_mod

    root = pro_mod._data_root()
    assert root.name == "data"
    assert str(root).endswith("data")


# ── I-11 懒代理不破坏 isinstance ────────────────────────────
def test_lazy_pro_passes_isinstance():
    from tdxlocal.pro import ProAPI, pro

    assert isinstance(pro, ProAPI)
    assert type(pro).__name__ == "_LazyPro"      # 但仍是代理
